"""Offline provider -> real discovery transaction -> actual serving predicates."""
import copy
import importlib.util
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import unittest
from unittest.mock import patch
from sqlalchemy import text, select

from test_fixture_discovery import database, Client, payload
from ingestion.season_inventory import run_season_inventory, load_state, windows
from backend.fixture_integrity import SCHEDULE, VENUES, RUNS, CURRENT_RUN, RunReceipt
from backend.fixture_coverage import serving_snapshot
from backend.provider_inventory import summarize, email_lines

DAY = date(2026, 11, 30)


def registry(country='Sweden', lid=113, known=2026):
    return dict(version=1, scopes=[dict(country=country, league_id=lid, display_name='Synthetic league',
        provider_season=known, display_season=str(known), venue_countries=[country],
        cadence='weekly', active_from='2026-01-01', active_until='2026-11-29',
        review_status='REVIEWED', approval_evidence=['existing scope'], review_evidence=['test'])])


def event(fid=990001, kickoff='2027-04-04T13:00:00+00:00'):
    value = payload(fid)
    value['fixture'].update(date=kickoff, status=dict(short='NS'),
        venue=dict(id=99001, name='Synthetic Swedish ground', city='Synthetic locality'))
    value['league'] = dict(id=113, season=2027, country='Sweden', round='1')
    value['goals'] = dict(home=None, away=None)
    return value


class Provider(Client):
    def __init__(self, items=None, seasons=None):
        super().__init__([])
        self.items = copy.deepcopy(items or [])
        self.metadata = [dict(league=dict(id=113), country=dict(name='Sweden'), seasons=seasons or [
            dict(year=2026, start='2026-04-01', end='2026-11-29', current=True),
            dict(year=2027, start='2027-04-01', end='2027-11-29', current=False)])]
        self.calls = []

    def get(self, endpoint, **kwargs):
        self.requests_made += 1
        self.calls.append((endpoint, kwargs))
        if endpoint == '/status':
            self.fresh = True
            return []
        return copy.deepcopy(self.metadata)

    def fixtures_between(self, lid, season, lo, hi):
        self.requests_made += 1
        self.calls.append(('/fixtures', (lid, season, lo, hi)))
        return [copy.deepcopy(item) for item in self.items
                if item['league']['id'] == lid and item['league']['season'] == season
                and lo <= item['fixture']['date'][:10] <= hi]


class SeasonInventoryTests(unittest.TestCase):
    def setUp(self):
        self.engine = database()
        self.addCleanup(self.engine.dispose)
        with self.engine.begin() as connection:
            connection.execute(text("INSERT INTO venues VALUES (99001,'Synthetic Swedish ground','Synthetic locality','Sweden',59.3,18.0,99001,NULL)"))

    def run_stage(self, client, day=DAY, previous=None, **kwargs):
        return run_season_inventory(self.engine, client, day, kwargs.pop('registry', registry()),
            previous=previous, write=True, ceiling=kwargs.pop('ceiling', 25), **kwargs)

    def summary(self, state, now=None):
        with self.engine.connect() as connection:
            snapshot = serving_snapshot(connection, now or datetime(2026,11,30,tzinfo=timezone.utc))
        return summarize(state, snapshot)

    def test_sweden_2027_detect_store_resolve_or_hold_and_reconcile(self):
        known = event()
        promoted = event(990002, '2027-04-05T13:00:00+00:00')
        promoted['teams']['home'] = dict(id=999999, name='Synthetic promoted club')
        conflict = event(990003, '2027-04-06T13:00:00+00:00')
        conflict['fixture']['venue']['city'] = 'Materially different locality'
        result = self.run_stage(Provider([known,promoted,conflict]))
        self.assertTrue(result['passed'], result)
        self.assertEqual(result['inserted'], 3)
        summary = self.summary(result['state'])
        scope = summary['scopes'][0]
        self.assertEqual((scope['provider_future_fixture_count'], scope['provider_ids_stored'],
                          scope['public'], scope['held']), (3,3,1,2))
        self.assertTrue(scope['inventory_complete'])
        self.assertEqual(len(result['slices']),8)  # Every actual provider date slice checked, including empty months.
        new_team = next(case for case in summary['cases'] if case['fixture_id']==990002)
        self.assertEqual(new_team['reason'], 'NEW_TEAM_IDENTITY')
        self.assertEqual(new_team['provider_teams']['home']['id'], 999999)
        with self.engine.connect() as connection:
            self.assertIsNone(connection.execute(text('SELECT home_team_id FROM fixtures WHERE fixture_id=990002')).scalar())
            self.assertEqual(connection.execute(text('SELECT count(*) FROM teams')).scalar(), 2)
            self.assertTrue(connection.execute(select(SCHEDULE.c.schedule_hold).where(SCHEDULE.c.fixture_id==990002)).scalar())
            self.assertEqual(connection.execute(text('SELECT venue_id FROM fixtures WHERE fixture_id=990001')).scalar(),99001)
            self.assertIsNone(connection.execute(text('SELECT venue_id FROM fixtures WHERE fixture_id=990003')).scalar())

    def test_same_state_retains_unresolved_work_without_refetching_its_slice(self):
        value = event(); value['teams']['home'] = dict(id=999999,name='Synthetic promoted')
        result = self.run_stage(Provider([value]))
        next_run = self.run_stage(Provider([]), day=DAY+timedelta(days=1), previous=result['state'])
        cases = self.summary(next_run['state'])['cases']
        self.assertTrue(any(case['fixture_id']==990001 and case['reason']=='NEW_TEAM_IDENTITY' for case in cases))

    def test_next_season_not_available_is_technical_only(self):
        client = Provider([], [dict(year=2026,start='2026-04-01',end='2026-11-29',current=True)])
        result = self.run_stage(client)
        self.assertEqual(result['metadata'][0]['state'],'NEXT_SEASON_NOT_AVAILABLE')
        self.assertEqual(result['state']['scopes'],{})
        # No inventory queue in a healthy empty stored snapshot means no email.
        snapshot=dict(snapshot_utc='2026-11-30T00:00:00+00:00', fixtures=[],policies=[],schedule=[],venues=[],actual_api_sql_eligible_ids=[])
        self.assertEqual(email_lines(summarize(result['state'],snapshot)),[])

    def test_no_unsupported_leagues_or_pending_scope_activation(self):
        client = Provider([event()]); client.metadata.append(dict(league=dict(id=99999),country=dict(name='Sweden'),seasons=client.metadata[0]['seasons']))
        result = self.run_stage(client)
        self.assertEqual(set(result['state']['scopes']),{'113/2027'})
        config = registry(); config['scopes'][0]['review_status']='PENDING_SCOPE_OR_SEASON_REVIEW'
        config['scopes'][0]['league_id']=99998
        client = Provider([event()]); result = self.run_stage(client, registry=config)
        self.assertEqual(client.requests_made,0)

    def test_cross_calendar_noncurrent_season_uses_provider_boundaries(self):
        client = Provider([event()], [dict(year=2026,start='2026-08-01',end='2027-06-30',current=False)])
        value = client.items[0]; value['league']['season']=2026
        result = self.run_stage(client)
        entry = result['state']['scopes']['113/2026']
        self.assertEqual(entry['metadata_end'],'2027-06-30')
        self.assertFalse(entry['new_season'])
        self.assertEqual(client.calls[1][1],(113,2026,'2026-11-30','2026-12-30'))

    def test_current_flag_does_not_choose_calendar_season(self):
        client = Provider([], [dict(year=2025,start='2025-08-01',end='2027-05-31',current=True)])
        result = self.run_stage(client, registry=registry(known=2025))
        self.assertIn('113/2025',result['state']['scopes'])
        self.assertNotIn('113/2026',result['state']['scopes'])

    def test_missing_dates_fail_closed_without_invented_end(self):
        client=Provider([], [dict(year=2027,current=False)])
        result=self.run_stage(client)
        self.assertEqual(result['exceptions'][0]['reason'],'SEASON_DATES_INCOMPLETE')
        self.assertFalse(result['state']['scopes'])
        self.assertEqual(client.requests_made,1)

    def test_slices_boundaries_and_more_than_fifty_use_existing_transactions(self):
        items=[event(991000+i, (datetime(2027,4,4,13,tzinfo=timezone.utc)+timedelta(minutes=i)).isoformat()) for i in range(101)]
        with self.engine.begin() as connection:
            for i,item in enumerate(items):
                for side,base in [('home',100000),('away',200000)]:
                    item['teams'][side]=dict(id=base+i,name='Synthetic '+str(base+i))
                    connection.execute(text('INSERT INTO teams VALUES (:id,:name)'),item['teams'][side])
        from ingestion.pipeline import apply_fixture_discovery_plan as real_apply
        with patch('ingestion.pipeline.apply_fixture_discovery_plan', wraps=real_apply) as apply:
            result=self.run_stage(Provider(items))
        self.assertTrue(result['passed'],result)
        self.assertEqual([len(call.kwargs['expected_rows']) for call in apply.call_args_list],[50,50,1])
        self.assertEqual(result['inserted'],101)
        self.assertEqual(list(windows(date(2026,12,1),date(2027,1,1))),[['2026-12-01','2026-12-31'],['2027-01-01','2027-01-01']])

    def test_exact_request_ceiling_includes_quota_bootstrap(self):
        client=Provider([event()]);client.fresh=False
        result=self.run_stage(client,ceiling=2)
        self.assertLessEqual(client.requests_made,2)
        self.assertEqual(result['inserted'],0)
        self.assertGreater(result['pending_slices'],0)

    def test_metadata_weekly_reused_and_no_freshness_bypass(self):
        client=Provider([]);result=self.run_stage(client)
        later=Provider([]);next_run=self.run_stage(later,previous=result['state'],day=DAY+timedelta(days=1))
        self.assertFalse(any(call[0]=='/leagues' for call in later.calls))
        scope=next_run['state']['scopes']['113/2027']
        self.assertEqual(scope['metadata_seen'],DAY.isoformat())

    def test_atomic_failure_leaves_pending_and_no_partial_insert(self):
        with patch('ingestion.pipeline.apply_fixture_discovery_plan', side_effect=ValueError('SYNTHETIC_BLOCKER')):
            result=self.run_stage(Provider([event()]))
        self.assertFalse(result['passed']);self.assertEqual(result['inserted'],0)
        self.assertTrue(result['state']['scopes']['113/2027']['pending'])
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT count(*) FROM fixtures WHERE fixture_id=990001')).scalar(),0)
        self.assertEqual(self.summary(result['state'])['missing_fixture_count'],1)

    def test_checkpoint_survives_after_committed_chunk_before_run_finish(self):
        receipt=RunReceipt(self.engine)
        token=CURRENT_RUN.set(receipt)
        try: result=self.run_stage(Provider([event()]))
        finally: CURRENT_RUN.reset(token)
        restored=load_state(self.engine)
        self.assertEqual(restored,result['state'])
        self.assertEqual(self.summary(restored)['scopes'][0]['provider_ids_stored'],1)

    def test_repeat_apply_is_zero_and_old_records_unchanged(self):
        first=self.run_stage(Provider([event()]))
        prior=copy.deepcopy(first['state']);prior['scopes']['113/2027']['pending']=[['2027-04-01','2027-05-01']]
        second=self.run_stage(Provider([event()]),previous=prior)
        self.assertTrue(second['passed']);self.assertEqual(second['inserted'],0)
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT league_id,venue_id FROM fixtures WHERE fixture_id=42')).one(),(39,None))
            for table in ['attendance','supporter_intents','photos','editorial','accounts']:
                self.assertEqual(connection.execute(text(f'SELECT content FROM {table}')).scalar(),'must remain unchanged')

    def test_provider_removal_and_kickoff_age_remove_from_provider_action_queue(self):
        result=self.run_stage(Provider([event()]))
        later=self.summary(result['state'],datetime(2027,4,5,tzinfo=timezone.utc))
        self.assertEqual(later['scopes'][0]['provider_future_fixture_count'],0)
        self.assertFalse(any(case['fixture_id']==990001 for case in later['cases']))

    def test_monitor_does_not_claim_unvisited_or_stale_season_complete(self):
        result=self.run_stage(Provider([event()]))
        later=self.summary(result['state'],datetime(2026,12,8,tzinfo=timezone.utc))
        self.assertFalse(later['scopes'][0]['inventory_complete'])
        self.assertEqual(later['scopes'][0]['stale_provider_fixture_ids'],[990001])

    def test_existing_binding_locality_conflict_is_quarantined_without_reassignment(self):
        first=self.run_stage(Provider([event()]))
        state=copy.deepcopy(first['state']);state['scopes']['113/2027']['pending']=[['2027-04-01','2027-05-01']]
        changed=event();changed['fixture']['venue']=dict(id=0,name=None,city='Different city')
        result=self.run_stage(Provider([changed]),previous=state)
        self.assertTrue(result['passed'],result)
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT venue_id FROM fixtures WHERE fixture_id=990001')).scalar(),99001)
            self.assertEqual(connection.execute(select(VENUES.c.state).where(VENUES.c.fixture_id==990001)).scalar(),'DISPUTED')
        scope=self.summary(result['state'])['scopes'][0]
        self.assertEqual((scope['public'],scope['held']),(0,1))

    def test_scoped_locality_and_missing_evidence_do_not_create_false_disputes(self):
        first=self.run_stage(Provider([event()]))
        for venue, config in [(dict(id=0,name=None,city=None),registry()),
                              (dict(id=0,name=None,city='Approved scoped city'),registry())]:
            config['venue_reviews']=[dict(venue_id=99001,localities=['Approved scoped city'])]
            state=copy.deepcopy(first['state']);state['scopes']['113/2027']['pending']=[['2027-04-01','2027-05-01']]
            value=event();value['fixture']['venue']=venue
            result=self.run_stage(Provider([value]),previous=state,registry=config)
            self.assertTrue(result['passed'],result)
            with self.engine.connect() as connection:
                self.assertEqual(connection.execute(select(VENUES).where(VENUES.c.fixture_id==990001)).all(),[])

    def test_verified_policy_stays_authoritative_and_manual_hold_is_not_released(self):
        first=self.run_stage(Provider([event()]))
        identity=dict(fixture_id=990001,league_id=113,season=2027,home_team_id=27251,away_team_id=18905)
        with self.engine.begin() as connection:
            connection.execute(VENUES.insert().values(fixture_id=990001,venue_id=99001,identity=identity,
                state='OFFICIAL_VERIFIED',source_url='https://official.example/event',evidence_sha256='a'*64,
                actor='MANUAL_REVIEW',revision=1,history=[]))
        state=copy.deepcopy(first['state']);state['scopes']['113/2027']['pending']=[['2027-04-01','2027-05-01']]
        changed=event();changed['fixture']['venue']['city']='Provider contradictory city'
        result=self.run_stage(Provider([changed]),previous=state)
        self.assertTrue(result['passed'],result)
        with self.engine.begin() as connection:
            policy=dict(connection.execute(select(VENUES).where(VENUES.c.fixture_id==990001)).mappings().one())
            self.assertEqual((policy['state'],policy['revision'],policy['actor']),('OFFICIAL_VERIFIED',1,'MANUAL_REVIEW'))
            connection.execute(VENUES.update().where(VENUES.c.fixture_id==990001).values(state='UNRESOLVED'))
        result=self.run_stage(Provider([event()]),previous=state)
        with self.engine.connect() as connection:
            policy=dict(connection.execute(select(VENUES).where(VENUES.c.fixture_id==990001)).mappings().one())
            self.assertEqual((policy['state'],policy['revision'],policy['actor']),('UNRESOLVED',1,'MANUAL_REVIEW'))
        self.assertTrue(any(case['fixture_id']==990001 and case['reviewed_hold'] for case in self.summary(result['state'])['cases']))

    def test_provider_snapshot_refresh_removes_absent_ids_but_not_stored_fixtures(self):
        first=self.run_stage(Provider([event()]))
        state=copy.deepcopy(first['state']);state['scopes']['113/2027']['pending']=[['2027-04-01','2027-05-01']]
        result=self.run_stage(Provider([]),previous=state)
        self.assertEqual(result['state']['scopes']['113/2027']['observations'],{})
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT count(*) FROM fixtures WHERE fixture_id=990001')).scalar(),1)

    def test_metadata_boundaries_extend_without_false_complete_claim(self):
        first=self.run_stage(Provider([]))
        state=copy.deepcopy(first['state']);state['scopes']['113/2027']['pending']=[]
        client=Provider([]);client.metadata[0]['seasons'][1]['end']='2027-12-12'
        result=self.run_stage(client,previous=state,day=DAY+timedelta(days=7))
        entry=result['state']['scopes']['113/2027']
        self.assertEqual(entry['metadata_end'],'2027-12-12')
        self.assertEqual(client.calls[-1][1][-1],'2027-12-12')
        self.assertEqual(entry['pending'],[])

    def test_unexpected_provider_event_fields_remain_explicit_ingestion_exceptions(self):
        bad=event();bad['teams']['home']['id']=None
        result=self.run_stage(Provider([bad]))
        self.assertEqual(result['inserted'],0)
        summary=self.summary(result['state'])
        self.assertEqual(summary['missing_fixture_count'],1)
        self.assertEqual(summary['scopes'][0]['ingestion_exceptions']['990001'],'MALFORMED_TEAM')

    def test_new_season_priority_and_small_budget_make_finite_progress(self):
        config=registry();config['scopes'].append(dict(config['scopes'][0],league_id=114,display_name='Second synthetic league'))
        client=Provider([]);client.metadata.append(dict(league=dict(id=114),country=dict(name='Sweden'),seasons=[dict(year=2026,start='2026-01-01',end='2027-06-30',current=True)]))
        first=self.run_stage(client,registry=config,ceiling=2)
        self.assertEqual(first['slices'][0]['season'],2027)
        self.assertEqual(first['provider_requests'],2)
        later=self.run_stage(Provider([]),previous=first['state'],registry=config,ceiling=1)
        self.assertEqual(later['provider_requests'],1)
        self.assertGreater(later['pending_slices'],0)

    def test_no_fixture_publication_from_missing_or_invalid_coordinates(self):
        with self.engine.begin() as connection:
            connection.execute(text('UPDATE venues SET latitude=NULL,longitude=NULL WHERE venue_id=99001'))
        result=self.run_stage(Provider([event()]))
        scope=self.summary(result['state'])['scopes'][0]
        self.assertEqual((scope['provider_ids_stored'],scope['public'],scope['held']),(1,0,1))

    def test_missing_status_is_not_silently_discarded(self):
        value=event();value['fixture']['status']={}
        result=self.run_stage(Provider([value]))
        self.assertEqual(result['inserted'],0)
        summary=self.summary(result['state'])
        self.assertEqual(summary['scopes'][0]['provider_future_fixture_count'],1)
        self.assertEqual(summary['missing_fixture_count'],1)
        self.assertIn('990001',summary['scopes'][0]['ingestion_exceptions'])

    def test_future_completed_provider_record_remains_a_persistent_exception(self):
        value=event();value['fixture']['status']['short']='FT';value['goals']=dict(home=1,away=0)
        first=self.run_stage(Provider([value]))
        self.assertEqual(first['inserted'],0)
        second=self.run_stage(Provider([]),previous=first['state'],day=DAY+timedelta(days=1))
        scope=self.summary(second['state'])['scopes'][0]
        self.assertEqual(scope['provider_future_fixture_count'],1)
        self.assertEqual(scope['ingestion_exceptions']['990001'],'INVALID_COMPLETED_FIXTURE')

    def test_actual_run_clock_excludes_already_elapsed_fixture_today(self):
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None): return datetime(2026,11,30,4,20,tzinfo=timezone.utc)
        client=Provider([event(990001,'2026-11-30T01:00:00+00:00'),event(990002,'2026-11-30T07:00:00+00:00')],
            [dict(year=2027,start='2026-11-30',end='2026-12-30',current=False)])
        with patch('ingestion.season_inventory.datetime',Clock):result=self.run_stage(client)
        self.assertEqual(result['inserted'],1)
        self.assertIn(dict(fixture_id=990001,reason='PROVIDER_STATUS_OR_KICKOFF_EXCLUDED'),result['accounting_exceptions'])
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT fixture_id FROM fixtures WHERE league_id=113')).scalars().all(),[990002])

    def test_postponed_future_fixture_stored_and_explicitly_excluded(self):
        value=event();value['fixture']['status']['short']='PST'
        result=self.run_stage(Provider([value]))
        self.assertEqual(result['inserted'],1)
        scope=self.summary(result['state'])['scopes'][0]
        self.assertEqual((scope['provider_future_fixture_count'],scope['provider_ids_stored'],scope['public'],scope['excluded']),(1,1,0,1))
        self.assertEqual(scope['missing_fixture_ids'],[])

    def test_distinct_unknown_clubs_do_not_collide_on_null_canonical_ids(self):
        first,second=event(),event(990002)
        first['teams']['home']=dict(id=999001,name='Synthetic promoted one')
        second['teams']['home']=dict(id=999002,name='Synthetic promoted two')
        result=self.run_stage(Provider([first,second]))
        self.assertTrue(result['passed'],result)
        self.assertEqual(result['inserted'],2)
        scope=self.summary(result['state'])['scopes'][0]
        self.assertEqual((scope['public'],scope['held']),(0,2))

    def test_partial_commit_count_and_bounded_resume_are_exact(self):
        items=[event(992000+i,(datetime(2027,4,4,13,tzinfo=timezone.utc)+timedelta(minutes=i)).isoformat())for i in range(201)]
        with self.engine.begin() as connection:
            for i,item in enumerate(items):
                for side,base in [('home',100000),('away',200000)]:
                    item['teams'][side]=dict(id=base+i,name='Synthetic '+str(base+i))
                    connection.execute(text('INSERT INTO teams VALUES (:id,:name)'),item['teams'][side])
        first=self.run_stage(Provider(items))
        self.assertTrue(first['passed'],first)
        self.assertEqual((first['inserted'],first['atomic_ingestion_calls']),(150,3))
        self.assertTrue(first['state']['scopes']['113/2027']['pending'])
        second=self.run_stage(Provider(items),previous=first['state'])
        self.assertTrue(second['passed'],second)
        self.assertEqual(second['inserted'],51)
        self.assertEqual(second['atomic_ingestion_calls'],2)
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT count(*) FROM fixtures WHERE league_id=113')).scalar(),201)

    def test_sweden_240_provider_240_stored_226_public_14_held_across_bounded_runs(self):
        items=[]
        with self.engine.begin() as connection:
            for i in range(16):
                connection.execute(text('INSERT INTO teams VALUES (:id,:name)'),dict(id=100000+i,name='Synthetic club '+str(i)))
                connection.execute(text('INSERT INTO venues VALUES (:id,:name,:city,\'Sweden\',:lat,18.0,:id,NULL)'),
                    dict(id=99100+i,name='Synthetic stadium '+str(i),city='Synthetic locality',lat=59.3+i/1000))
        for week in range(30):
            for match in range(8):
                home,away=2*match,2*match+1
                value=event(995000+8*week+match,(datetime(2027,4,4,13,tzinfo=timezone.utc)+timedelta(weeks=week)).isoformat())
                value['teams']=dict(home=dict(id=100000+home,name='Synthetic club '+str(home)),away=dict(id=100000+away,name='Synthetic club '+str(away)))
                value['fixture']['venue']=dict(id=99100+home,name='Synthetic stadium '+str(home),city='Synthetic locality')
                if match==0 and week<14:
                    value['teams']['home']=dict(id=999999,name='Synthetic promoted club')
                items.append(value)
        state=None;inserted=0;runs=[]
        for offset in range(3):
            result=self.run_stage(Provider(items),previous=state,day=DAY+timedelta(days=offset))
            self.assertTrue(result['passed'],result)
            self.assertLessEqual(result['atomic_ingestion_calls'],3)
            self.assertLessEqual(result['provider_requests'],25)
            inserted+=result['inserted'];state=result['state'];runs.append(result['inserted'])
        self.assertEqual(inserted,240)
        summary=self.summary(state,datetime(2026,12,2,tzinfo=timezone.utc))
        scope=summary['scopes'][0]
        self.assertTrue(scope['inventory_complete'])
        self.assertEqual((scope['provider_future_fixture_count'],scope['provider_ids_stored'],scope['public'],scope['held']),(240,240,226,14))
        group=next(group for group in summary['dependencies'] if group['dependency']=='NEW_TEAM_IDENTITY:999999')
        self.assertEqual(group['affected_fixture_count'],14)

    def test_later_provider_cancellation_quarantines_and_retires_unknown_team_work(self):
        promoted=event(990002,'2027-04-05T13:00:00+00:00');promoted['teams']['home']=dict(id=999999,name='Synthetic promoted')
        first=self.run_stage(Provider([event(),promoted]))
        state=copy.deepcopy(first['state']);state['scopes']['113/2027']['pending']=[['2027-04-01','2027-05-01']]
        cancelled=[event(),promoted]
        for value in cancelled:value['fixture']['status']['short']='CANC'
        result=self.run_stage(Provider(cancelled),previous=state)
        self.assertTrue(result['passed'],result)
        summary=self.summary(result['state'])
        self.assertEqual(summary['scopes'][0]['public'],0)
        self.assertFalse(any(case['fixture_id']in (990001,990002)for case in summary['cases']))
        self.assertIn(990002,[item['fixture_id']for item in summary['retired_provider_events']])
        with self.engine.connect() as connection:
            self.assertTrue(connection.execute(select(SCHEDULE.c.schedule_hold).where(SCHEDULE.c.fixture_id==990001)).scalar())
            self.assertEqual(connection.execute(text('SELECT status FROM fixtures WHERE fixture_id=990001')).scalar(),'NS')
            self.assertEqual(connection.execute(text('SELECT venue_id FROM fixtures WHERE fixture_id=990001')).scalar(),99001)


if __name__=='__main__': unittest.main()
