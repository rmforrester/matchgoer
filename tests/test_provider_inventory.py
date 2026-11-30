"""Local monitor contract and rotating budget simulations; no live endpoints."""
import copy
import importlib.util
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'ingestion/tests')]
from test_season_inventory import Provider, registry, event, DAY
from ingestion.global_discovery import load_registry, configured_scope
from ingestion.season_inventory import run_season_inventory
from ingestion.api_football import ApiFootballClient
from backend.provider_inventory import email_lines, summarize


def load(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


class ProviderInventoryMonitorTests(unittest.TestCase):
    def setUp(self):
        self.monitor=load('candidate_inventory_monitor',ROOT/'ops/production_sources/season-rollover/backend/fixture_integrity_email_monitor.py')
        self.presentation=load('candidate_inventory_presentation',ROOT/'ops/production_sources/season-rollover/backend/fixture_integrity_email_presentation.py')
        self.inventory=dict(status='CHECKED',scopes=[],new_seasons=[],missing_fixture_count=0,
            actionable_fixture_count=0,reviewed_hold_fixture_count=0,incomplete_seasons=0,
            dependencies=[],cases=[],metadata_exceptions=[],metadata_pending_countries=[])
        self.health=dict(passed=True,reason='OK',run_id='synthetic')
        self.summary=dict(urgent=[],groups=[],deferred_scopes=[],current_facts_rechecked=True,
            critical_count=0,warning_count=0,league_coverage=dict(status='CHECKED',primary_period='FULL_SEASON',
            version='discover-full-season-stored-v2',leagues=[],totals={'Worldwide':{'FULL_SEASON':{'missing':0}}}))

        from backend.fixture_coverage import summarize as coverage_summary
        self.summary['league_coverage']=coverage_summary(dict(snapshot_utc='2026-11-30T00:00:00+00:00',fixtures=[],policies=[],schedule=[],venues=[],actual_api_sql_eligible_ids=[]),{})

    def test_no_next_season_is_quiet_and_no_second_email_system(self):
        self.summary['provider_inventory']=self.inventory
        self.assertIsNone(self.monitor.message(self.health,self.summary,datetime.now(timezone.utc)))

    def test_actionable_inventory_sends_existing_monitor_summary_maximum_three_examples(self):
        inv=copy.deepcopy(self.inventory);inv['actionable_fixture_count']=1000
        inv['dependencies']=[dict(dependency=str(i),reason='NEW_TEAM_IDENTITY',affected_fixture_count=1,
            first_kickoff='2027-04-01T13:00:00+00:00',reviewed_hold=False)for i in range(1000)]
        self.summary['provider_inventory']=inv
        with patch.dict(sys.modules,{'backend.fixture_integrity_email_presentation':self.presentation}):
            message=self.monitor.message(self.health,self.summary,datetime.now(timezone.utc))
        self.assertIn('UNRESOLVED FUTURE INVENTORY: 1000',message['text'])
        self.assertEqual(message['text'].count('NEW_TEAM_IDENTITY:'),3)
        detail=self.monitor.technical_summary(self.health,self.summary,datetime.now(timezone.utc))
        self.assertEqual(len(detail['provider_inventory']['dependencies']),1000)

    def test_metadata_exceptions_are_visible_but_not_absent_next_season_noise(self):
        inv=copy.deepcopy(self.inventory);inv['metadata_exceptions']=[dict(reason='SEASON_DATES_INCOMPLETE')]
        self.assertTrue(any('metadata' in line for line in email_lines(inv)))
        inv=copy.deepcopy(self.inventory);inv['metadata_pending_countries']=['Sweden']
        self.assertTrue(any('pending/stale' in line for line in email_lines(inv)))

    def test_existing_locality_semantics_still_separate_equivalent_and_incomplete(self):
        from test_monitor_semantics import row,detail,NOW
        self.assertEqual(self.monitor.diagnostic_review(detail(),row(approved_localities=['Goteborg','Gothenburg']),NOW),'VERIFIED_SCOPED_EQUIVALENT')
        self.assertEqual(self.monitor.diagnostic_review(detail(),row(),NOW),'MATERIAL_LOCALITY_REVIEW')

    def test_unknown_monitor_inventory_status_cannot_claim_green(self):
        self.summary['provider_inventory']=dict(status='UNAVAILABLE')
        with patch.dict(sys.modules,{'backend.fixture_integrity_email_presentation':self.presentation}):
            message=self.monitor.message(self.health,self.summary,datetime.now(timezone.utc))
        self.assertTrue(message['subject'].startswith('[AMBER]'))


class ProviderInventoryBudgetTests(unittest.TestCase):
    def test_actual_supported_footprint_metadata_rotates_within_seven_runs(self):
        data=load_registry();supported=[item for item in data['scopes']if configured_scope(item)]
        countries={item['country']for item in supported}
        class RegionalProvider(Provider):
            def get(self,endpoint,**kwargs):
                self.requests_made+=1;self.calls.append((endpoint,kwargs))
                return [dict(league=dict(id=item['league_id']),country=dict(name=item['country']),
                    seasons=[dict(year=item['provider_season']+1,start='2027-04-01',end='2027-04-30',current=False)])
                    for item in supported if item['country']==kwargs.get('country')]
        state=None;receipts=[]
        for offset in range(7):
            client=RegionalProvider([])
            result=run_season_inventory(None,client,DAY+timedelta(days=offset),data,
                write=False,previous=state,ceiling=50)
            self.assertLessEqual(client.requests_made,50)
            self.assertLessEqual(len([x for x in client.calls if x[0]=='/leagues']),9)
            state=result['state'];receipts.append(result)
        self.assertEqual(set(state['countries']),countries)
        self.assertTrue(any(result['pending_slices'] for result in receipts))
        # Bounded pressure is explicitly pending, never a false completeness pass.
        for offset in range(7,25):
            client=RegionalProvider([])
            result=run_season_inventory(None,client,DAY+timedelta(days=offset),data,
                write=False,previous=state,ceiling=50);state=result['state']
        self.assertTrue(all(entry['cycle_completed']for entry in state['scopes'].values()))

    def test_metadata_transport_rejects_truncated_response(self):
        with tempfile.TemporaryDirectory()as directory:
            client=ApiFootballClient('synthetic',Path(directory),min_request_interval=0)
            response=Mock();response.status_code=200;response.headers={}
            response.json.return_value=dict(response=[dict(league=dict(id=113))],errors=[],results=2,paging=dict(current=1,total=2))
            with patch.object(client.session,'get',return_value=response):
                with self.assertRaisesRegex(RuntimeError,'incomplete inventory'):
                    client.get('/leagues',use_cache=False,complete_inventory=True,country='Sweden')

    def test_transport_complete_inventory_control_never_sent_to_provider(self):
        with tempfile.TemporaryDirectory()as directory:
            client=ApiFootballClient('synthetic',Path(directory),min_request_interval=0)
            response=Mock();response.status_code=200;response.headers={}
            response.json.return_value=dict(response=[],errors=[],results=0,paging=dict(current=1,total=1))
            with patch.object(client.session,'get',return_value=response)as get:
                client.get('/leagues',use_cache=False,complete_inventory=True,country='Sweden')
            self.assertEqual(get.call_args.kwargs['params'],dict(country='Sweden'))


if __name__=='__main__':unittest.main()
