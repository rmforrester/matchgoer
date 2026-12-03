"""Real disposable PostgreSQL + API authorization. Never run against production."""
import unittest,time
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import func
from database import engine,SessionLocal
from models import User,AnonymousSession,UserIdentity,Venue,Fixture,InterestedFixture,VenueVisit,AwayDayReview,MatchdayTip,SocialEvent
from main import app
import identity

class GuestDiscoveryTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  assert engine.url.host in("127.0.0.1","localhost") and engine.url.database.startswith("guest_discovery_"),"DISPOSABLE_DATABASE_ONLY"
  cls.db=SessionLocal();cls.venue=Venue(name="Test Ground",city="London",country="England",latitude=51.5,longitude=-0.12);cls.db.add(cls.venue);cls.db.flush()
  cls.fixture=Fixture(fixture_date=datetime.now(timezone.utc)+timedelta(days=5),venue_id=cls.venue.venue_id,league_id=39,league_name="Premier League",season=2026,country="England",status="NS",home_team="Test Home",away_team="Test Away",home_team_id=1,away_team_id=2);cls.past=Fixture(fixture_date=datetime.now(timezone.utc)-timedelta(days=5),venue_id=cls.venue.venue_id,league_id=39,league_name="Premier League",season=2026,country="England",status="FT",home_team="Past Home",away_team="Past Away",home_team_id=1,away_team_id=2);cls.db.add_all([cls.fixture,cls.past]);cls.db.commit()
 def setUp(self):
  self.client=TestClient(app);self.db=SessionLocal();self.subject="guest-security-"+str(time.time_ns());self.reg=User(is_anonymous=False,account_status="registered");self.legacy=User(is_anonymous=True,account_status="anonymous");self.db.add_all([self.reg,self.legacy]);self.db.flush();self.cookie="legacy-"+self.subject;self.db.add_all([AnonymousSession(session_id=self.cookie,user_id=self.legacy.user_id),UserIdentity(user_id=self.reg.user_id,issuer="https://synthetic.test/auth/v1",subject=self.subject)]);self.db.commit()
  self.verify=patch("identity._verified_provider_identity",return_value=("https://synthetic.test/auth/v1",self.subject));self.verify.start();self.addCleanup(self.verify.stop)
 def tearDown(self):self.client.close();self.db.close()
 def counts(self):
  self.db.expire_all();return tuple(self.db.query(func.count(model.__table__.c[list(model.__table__.primary_key.columns)[0].name])).scalar()for model in[User,AnonymousSession,InterestedFixture,VenueVisit,AwayDayReview,MatchdayTip,SocialEvent])
 def test_guest_session_and_public_reads_never_create_identity_or_personal_rows(self):
  before=self.counts();v=self.venue.venue_id;fid=self.fixture.fixture_id
  for path in["/session?create=false","/leagues",f"/venue/{v}",f"/fixtures/{fid}/social",f"/fixtures/{fid}/know",f"/venues/{v}/guide",f"/venues/{v}/fixtures","/nearby?latitude=51.5&longitude=-0.12&radius=25"]:
   r=self.client.get(path);self.assertEqual(r.status_code,200,(path,r.text));self.assertNotIn("set-cookie",r.headers);self.assertEqual(self.counts(),before,path)
   if path.startswith("/nearby"):
    self.assertIn(fid,[row["fixture_id"] for row in r.json()])
   if path.endswith("/social"):
    self.assertIsNone(r.json()["profile"]);self.assertIsNone(r.json()["own_review"]);self.assertFalse(r.json()["own_attendance"]["attended"])
 def test_both_no_identity_and_legacy_cookie_cannot_write_personal_state(self):
  fid=self.fixture.fixture_id;v=self.venue.venue_id
  actions=[("post",f"/fixtures/{fid}/interested",None),("put",f"/fixtures/{fid}/going",{"going":True}),("post",f"/fixtures/{self.past.fixture_id}/attendance",None),("post",f"/venues/{v}/visits",{"collection_only":True}),("post",f"/venues/{v}/away-day-reviews",{"venue_id":v}),("post","/tips",{"venue_id":v,"tip":"A synthetic test tip."})]
  for legacy in[False,True]:
   self.client.cookies.clear()
   if legacy:self.client.cookies.set("terrace_session",self.cookie)
   before=self.counts()
   for method,path,body in actions:
    with self.subTest(legacy=legacy,path=path):
     r=self.client.request(method,path,json=body);self.assertEqual(r.status_code,401,(path,r.text));self.assertNotIn("set-cookie",r.headers);self.assertEqual(self.counts(),before)
 def test_legacy_identity_and_history_remain_readable_and_unchanged(self):
  self.db.add(InterestedFixture(user_id=self.legacy.user_id,fixture_id=self.fixture.fixture_id));self.db.commit();before=self.counts();self.client.cookies.set("terrace_session",self.cookie)
  r=self.client.get("/session?create=false");self.assertEqual(r.json()["user_id"],self.legacy.user_id);self.assertTrue(r.json()["anonymous_activity"]);self.assertEqual(self.client.get("/interested").status_code,200);self.assertEqual(self.counts(),before)
 def test_registered_account_can_save_go_attend_and_record_ground(self):
  h={"Authorization":"Bearer synthetic"};fid=self.fixture.fixture_id;v=self.venue.venue_id
  for method,path,body in[("post",f"/fixtures/{fid}/interested",None),("put",f"/fixtures/{fid}/going",{"going":True}),("post",f"/fixtures/{self.past.fixture_id}/attendance",None),("post",f"/venues/{v}/visits",{"collection_only":True})]:
   r=self.client.request(method,path,headers=h,json=body);self.assertEqual(r.status_code,200,(path,r.text))
   if path.endswith("/going"):self.assertTrue(self.client.get(f"/fixtures/{fid}/social",headers=h).json()["going"])
 def test_anonymous_cookie_cannot_read_registered_private_history(self):
  self.db.add(InterestedFixture(user_id=self.reg.user_id,fixture_id=self.fixture.fixture_id));self.db.commit();self.client.cookies.set("terrace_session",self.cookie);r=self.client.get("/interested");self.assertEqual(r.status_code,200);self.assertFalse(any(x["fixture_id"]==self.fixture.fixture_id for x in r.json()))
 def test_legacy_creating_session_path_is_explicitly_preserved(self):
  before=self.counts();r=self.client.get("/session");self.assertEqual(r.status_code,200);self.assertIn("terrace_session",r.headers["set-cookie"]);after=self.counts();self.assertEqual(after[0],before[0]+1);self.assertEqual(after[1],before[1]+1)

 def test_registered_contribution_uses_existing_registered_owner(self):
  r=self.client.post("/tips",headers={"Authorization":"Bearer synthetic"},json={"venue_id":self.venue.venue_id,"tip":"A registered synthetic test tip."});self.assertEqual(r.status_code,200,r.text);self.db.expire_all();tip=self.db.query(MatchdayTip).filter(MatchdayTip.tip_id==r.json()["tip_id"]).one();self.assertEqual(tip.author_user_id,self.reg.user_id)
 def test_all_bounded_personal_mutators_share_registered_authorization(self):
  from identity import required_registered_identity
  names={"mark_fixture_interested","remove_fixture_interested","update_going","record_fixture_attendance","remove_fixture_attendance","record_manual_venue_visit","update_venue_visit_fixture","delete_personal_matchday","delete_personal_ground","create_away_day_review","update_away_day_review","create_tip","mark_tip_helpful","report_tip","create_profile","update_registered_profile","update_meeting_intent","create_board_post","delete_board_post","report_board_post"}
  routes={r.endpoint.__name__:r for r in app.routes if hasattr(r,"endpoint")}
  absent={"delete_personal_matchday","delete_personal_ground"}
  self.assertFalse(absent.intersection(routes),"Do not reintroduce absent historical endpoints")
  before=self.counts()
  for path,expected in [(f"/venues/{self.venue.venue_id}/collection",404),(f"/venues/{self.venue.venue_id}/visits/999999",405)]:
   self.assertEqual(self.client.delete(path).status_code,expected)
  self.assertEqual(self.counts(),before)
  for name in names:
   if name not in absent:self.assertIn(required_registered_identity,[d.call for d in routes[name].dependant.dependencies],name)
