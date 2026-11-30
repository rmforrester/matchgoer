"""Fixed loopback PostgreSQL only, same production SQL primitives and serving filters."""
import copy
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from sqlalchemy import select, text
import test_fixture_discovery_postgres as pg
from test_season_inventory import Provider, registry, event, DAY
from ingestion.season_inventory import run_season_inventory, load_state
from backend.fixture_integrity import CURRENT_RUN, RunReceipt, SCHEDULE, VENUES, RUNS
from backend.fixture_coverage import serving_snapshot
from backend.provider_inventory import summarize


@unittest.skipUnless(os.getenv('MATCHGOER_LOCAL_POSTGRES_TEST')=='TRUE','Explicit loopback PostgreSQL opt-in required')
class SeasonInventoryPostgresTests(unittest.TestCase):
    def setUp(self):
        pg.DiscoveryPostgresTests.setUp(self)
        with self.engine.begin() as connection:
            connection.execute(text("INSERT INTO venues VALUES (99001,'Synthetic Swedish ground','Synthetic locality','Sweden',59.3,18.0,99001,NULL)"))

    def tearDown(self):
        pg.DiscoveryPostgresTests.tearDown(self)

    def run_stage(self, items, previous=None):
        return run_season_inventory(self.engine,Provider(items),DAY,registry(),write=True,ceiling=25,previous=previous)

    def test_sweden_real_sql_public_held_and_new_team_persistence(self):
        promoted=event(990002,'2027-04-05T13:00:00+00:00');promoted['teams']['home']=dict(id=999999,name='Synthetic promoted')
        conflict=event(990003,'2027-04-06T13:00:00+00:00');conflict['fixture']['venue']['city']='Different locality'
        receipt=RunReceipt(self.engine);token=CURRENT_RUN.set(receipt)
        try:result=self.run_stage([event(),promoted,conflict])
        finally:CURRENT_RUN.reset(token)
        self.assertTrue(result['passed'],result)
        with self.engine.connect() as connection:
            snapshot=serving_snapshot(connection,datetime(2026,11,30,tzinfo=timezone.utc))
            self.assertEqual(connection.execute(text('SELECT count(*) FROM teams')).scalar(),2)
        scope=summarize(load_state(self.engine),snapshot)['scopes'][0]
        self.assertEqual((scope['provider_future_fixture_count'],scope['provider_ids_stored'],scope['public'],scope['held']),(3,3,1,2))
        self.assertNotIn(990002,snapshot['actual_api_sql_eligible_ids'])

    def test_exact_idempotence_of_fixture_and_verified_policy_rows(self):
        result=self.run_stage([event()]);self.assertTrue(result['passed'])
        with self.engine.begin() as connection:
            identity=dict(fixture_id=990001,league_id=113,season=2027,home_team_id=27251,away_team_id=18905)
            connection.execute(VENUES.insert().values(fixture_id=990001,venue_id=99001,identity=identity,state='OFFICIAL_VERIFIED',
                source_url='https://official.example/event',evidence_sha256='a'*64,actor='MANUAL',revision=1,history=[]))
            before=dict(connection.execute(select(VENUES).where(VENUES.c.fixture_id==990001)).mappings().one())
        previous=copy.deepcopy(result['state']);previous['scopes']['113/2027']['pending']=[['2027-04-01','2027-05-01']]
        repeated=self.run_stage([event()],previous)
        self.assertEqual(repeated['inserted'],0)
        with self.engine.connect() as connection:
            self.assertEqual(dict(connection.execute(select(VENUES).where(VENUES.c.fixture_id==990001)).mappings().one()),before)
            self.assertEqual(connection.execute(text('SELECT venue_id FROM fixtures WHERE fixture_id=990001')).scalar(),99001)

    def test_mid_transaction_failure_rolls_back_fixture_and_sidecars(self):
        import backend.fixture_integrity as integrity
        real=integrity.transaction_integrity
        def fail(*args,**kwargs):
            real(*args,**kwargs)
            raise ValueError('SYNTHETIC_FAILURE_AFTER_SIDECARS')
        with patch.object(integrity,'transaction_integrity',side_effect=fail):
            result=self.run_stage([event()])
        self.assertFalse(result['passed'])
        with self.engine.connect() as connection:
            for table in ['fixtures','fixture_schedule_integrity','fixture_venue_verifications']:
                self.assertEqual(connection.execute(text(f'SELECT count(*) FROM {table} WHERE fixture_id=990001')).scalar(),0)
            self.assertEqual(connection.execute(text('SELECT count(*) FROM fixtures')).scalar(),1)
        self.assertTrue(result['state']['scopes']['113/2027']['pending'])

    def test_checkpoint_and_final_receipt_survive_partial_run(self):
        run=RunReceipt(self.engine);token=CURRENT_RUN.set(run)
        try:result=self.run_stage([event()])
        finally:CURRENT_RUN.reset(token)
        run.finish({},error='SYNTHETIC_LATER_FAILURE')
        self.assertEqual(load_state(self.engine),result['state'])
        with self.engine.connect() as connection:
            receipt=connection.execute(select(RUNS.c.receipt).where(RUNS.c.run_id==run.run_id)).scalar_one()
        self.assertEqual(receipt['provider_inventory']['status'],'CHECKED')

    def test_preimage_conflict_quarantines_without_overwriting_ground(self):
        first=self.run_stage([event()]);previous=first['state'];previous['scopes']['113/2027']['pending']=[['2027-04-01','2027-05-01']]
        changed=event();changed['fixture']['venue']=dict(id=0,name=None,city='Wrong locality')
        result=self.run_stage([changed],previous)
        self.assertTrue(result['passed'],result)
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT venue_id FROM fixtures WHERE fixture_id=990001')).scalar(),99001)
            self.assertEqual(connection.execute(select(VENUES.c.state).where(VENUES.c.fixture_id==990001)).scalar(),'DISPUTED')

    def test_sweden_actual_public_geographic_handler_months_before_kickoff(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session, sessionmaker
        from fastapi import Response
        import main as api
        from models import Base, Team, Venue
        from backend.fixture_integrity import META
        with self.admin.begin() as connection:
            connection.exec_driver_sql('CREATE SCHEMA season_inventory_api_test')
        engine=create_engine('postgresql+psycopg2://fixture_test@127.0.0.1:55439/postgres',
            connect_args={'options':'-c search_path=season_inventory_api_test'})
        try:
            Base.metadata.create_all(engine);META.create_all(engine)
            with Session(engine) as session:
                session.add_all([Team(team_id=27251,team_name='Boise'),Team(team_id=18905,team_name='One Knoxville'),
                    Venue(venue_id=99001,provider_venue_id=99001,name='Synthetic Swedish ground',city='Synthetic locality',
                          country='Sweden',latitude=59.3,longitude=18.0)])
                session.commit()
            promoted=event(990002,'2027-04-05T13:00:00+00:00');promoted['teams']['home']=dict(id=999999,name='Synthetic promoted')
            conflict=event(990003,'2027-04-06T13:00:00+00:00');conflict['fixture']['venue']['city']='Wrong locality'
            result=run_season_inventory(engine,Provider([event(),promoted,conflict]),DAY,registry(),write=True,ceiling=25)
            self.assertTrue(result['passed'],result)
            with patch.object(api,'SessionLocal',sessionmaker(bind=engine)):
                public=api.get_nearby(Response(),59.3,18.0,radius=1,date='2027-04-04',league_id=[113],season=2027,limit=500,offset=0)
                self.assertEqual([row['fixture_id']for row in public],[990001])
                for day in ['2027-04-05','2027-04-06']:
                    self.assertEqual(api.get_nearby(Response(),59.3,18.0,radius=1,date=day,league_id=[113],season=2027,limit=500,offset=0),[])
        finally:
            engine.dispose()
            with self.admin.begin() as connection:connection.exec_driver_sql('DROP SCHEMA season_inventory_api_test CASCADE')

    def test_real_client_wrapper_accounts_for_every_returned_provider_id(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock
        from ingestion.api_football import ApiFootballClient
        invalid=event(990002,'2027-04-05T13:00:00+00:00');invalid['teams']['home']['name']=''
        events=[event(),invalid]
        with TemporaryDirectory() as directory:
            client=ApiFootballClient('synthetic',Path(directory),min_request_interval=0)
            def reply(url,params=None,**kwargs):
                if url.endswith('/status'):records={}
                elif url.endswith('/leagues'):records=Provider([]).metadata
                else:records=[item for item in events if params['from']<=item['fixture']['date'][:10]<=params['to']]
                response=Mock();response.status_code=200
                response.headers={'x-ratelimit-requests-remaining':'1000','x-ratelimit-remaining':'200'}
                response.json.return_value=dict(response=records,errors=[],results=len(records),paging=dict(current=1,total=1))
                return response
            receipt=RunReceipt(self.engine);token=CURRENT_RUN.set(receipt)
            try:
                with patch.object(client.session,'get',side_effect=reply):
                    inventory=run_season_inventory(self.engine,client,DAY,registry(),write=True,ceiling=25)
            finally:CURRENT_RUN.reset(token)
            receipt.finish(dict(execution_success=True,complete=False,
                global_fixture_discovery=dict(season_inventory=inventory)))
        with self.engine.connect() as connection:
            result=connection.execute(select(RUNS.c.receipt).where(RUNS.c.run_id==receipt.run_id)).scalar_one()
        self.assertEqual(result['accounting']['returned_unique_ids'],2)
        self.assertEqual(result['accounting']['inserted'],1)
        self.assertEqual(result['accounting']['unaccounted_missing_ids'],[])
        self.assertEqual(result['accounting']['rejects'],[dict(fixture_id=990002,reason='MALFORMED_TEAM')])
        self.assertEqual(result['provider_inventory']['missing_fixture_count'],1)


if __name__=='__main__':unittest.main()
