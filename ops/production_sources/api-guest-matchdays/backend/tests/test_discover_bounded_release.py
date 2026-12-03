import unittest,json
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from database import SessionLocal,engine
from models import Venue,Fixture
import main
METRICS=[]
class BoundedDiscoverTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  assert engine.url.host in ('localhost','127.0.0.1')and engine.url.database.startswith('guest_discovery_')
  db=SessionLocal();v=Venue(name='Bounded test ground',city='London',country='England',latitude=51.5,longitude=-.12);db.add(v);db.flush();cls.venue_id=v.venue_id;cls.league=998877
  cls.when=datetime.now(timezone.utc).replace(hour=15,minute=0,second=0,microsecond=0)+timedelta(days=10)
  rows=[Fixture(venue_id=v.venue_id,fixture_date=cls.when+timedelta(days=i%300),home_team='Release Home',away_team='Release Away',home_team_id=101,away_team_id=102,league_id=cls.league,league_name='Synthetic',season=2026,status='NS',country='England')for i in range(5000)];db.add_all(rows);db.commit();cls.ids=sorted((r.fixture_date,r.fixture_id)for r in rows);db.close()
 def request(self,limit=20,**kw):
  loaded=[];original=main.canonical_fixtures
  def project(db,rows):loaded.append(len(rows));return original(db,rows)
  params={'latitude':51.5,'longitude':-.12,'radius':100000,'league_id':self.league,'limit':limit,**kw}
  with TestClient(main.app)as c,patch('main.canonical_fixtures',side_effect=project):r=c.get('/nearby',params=params)
  self.assertEqual(r.status_code,200,r.text);self.assertLessEqual(sum(loaded),limit);METRICS.append({'limit':limit,'fixture_rows_materialized':sum(loaded),'returned':len(r.json()),'total':int(r.headers['x-total-matches'])});return r
 def test_limit_one_materializes_one_fixture(self):
  r=self.request(1);self.assertEqual(len(r.json()),1);self.assertEqual(r.json()[0]['fixture_id'],self.ids[0][1]);self.assertEqual(r.headers['x-total-matches'],'5000')
 def test_limit_twenty_and_second_page_are_stable(self):
  a=self.request(20);b=self.request(20,offset=20);self.assertEqual([x['fixture_id']for x in a.json()],[i for d,i in self.ids[:20]]);self.assertEqual([x['fixture_id']for x in b.json()],[i for d,i in self.ids[20:40]]);self.assertEqual(a.headers['x-results-limited'],'true')
 def test_map_bounds_preserve_page_and_count(self):
  r=self.request(20,north=52,south=51,east=0,west=-1);self.assertEqual(len(r.json()),20);self.assertEqual(r.headers['x-total-matches'],'5000')
 def test_exact_date_and_competition_filter(self):
  day=self.when.date().isoformat();r=self.request(20,date=day);expected=[i for d,i in self.ids if d.date().isoformat()==day];self.assertEqual([x['fixture_id']for x in r.json()],expected);self.assertEqual(int(r.headers['x-total-matches']),len(expected))
 def test_radius_applies_before_limit_not_after(self):
  db=SessionLocal();outside=Venue(name='Outside radius',city='Outside',country='England',latitude=51.86,longitude=.43);db.add(outside);db.flush();rows=[Fixture(venue_id=outside.venue_id,fixture_date=self.when-timedelta(days=1),home_team='Outside Home',away_team='Outside Away',home_team_id=103,away_team_id=104,league_id=self.league,season=2026,status='NS')for _ in range(25)];db.add_all(rows);db.commit();r=self.request(1,radius=25);self.assertEqual(r.json()[0]['venue_id'],self.venue_id);self.assertEqual(r.headers['x-total-matches'],'5000');[db.delete(row)for row in rows];db.delete(outside);db.commit();db.close()
 def test_canonical_root_coordinates_used_before_limit(self):
  db=SessionLocal();root=Venue(name='Remote canonical ground',city='Paris',country='France',latitude=48.85,longitude=2.35);db.add(root);db.flush();alias=Venue(name='Old ground identity',city='London',country='England',latitude=51.5,longitude=-.12,canonical_venue_id=root.venue_id,equivalence_source="https://official.example.test/verified-equivalence");db.add(alias);db.flush();f=Fixture(venue_id=alias.venue_id,fixture_date=self.when-timedelta(days=2),home_team='Alias Home',away_team='Alias Away',home_team_id=105,away_team_id=106,league_id=self.league,season=2026,status='NS');db.add(f);db.commit();r=self.request(1,radius=25);self.assertNotEqual(r.json()[0]['fixture_id'],f.fixture_id);self.assertEqual(r.headers['x-total-matches'],'5000');db.delete(f);db.delete(alias);db.flush();db.delete(root);db.commit();db.close()
