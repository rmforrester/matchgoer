from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from backend.tests.test_guest_discovery import GuestDiscoveryTests
from main import app
from models import InterestedFixture

class GuestBatchImportTests(GuestDiscoveryTests):
 def send(self,going):
  return self.client.post(f"/fixtures/{self.fixture.fixture_id}/going",headers={"Authorization":"Bearer synthetic"},json={"going":going,"create_only":True})
 def test_create_only_interested_and_retry(self):
  for _ in range(2):
   r=self.send(False);self.assertEqual(r.status_code,200,r.text);self.assertFalse(r.json()["going"])
  self.db.expire_all();self.assertEqual(self.db.query(InterestedFixture).filter_by(user_id=self.reg.user_id,fixture_id=self.fixture.fixture_id).count(),1)
 def test_create_only_going_and_retry(self):
  for _ in range(2):self.assertEqual(self.send(True).status_code,200)
  self.db.expire_all();self.assertEqual(self.db.query(InterestedFixture).filter_by(user_id=self.reg.user_id,fixture_id=self.fixture.fixture_id).count(),1)
 def test_interested_conflict_never_upgrades_existing_account(self):
  self.assertEqual(self.send(False).status_code,200);self.assertEqual(self.send(True).status_code,409)
  self.db.expire_all();self.assertFalse(self.db.query(InterestedFixture).filter_by(user_id=self.reg.user_id,fixture_id=self.fixture.fixture_id).one().going)
 def test_going_conflict_never_downgrades_existing_account(self):
  self.assertEqual(self.send(True).status_code,200);self.assertEqual(self.send(False).status_code,409)
  self.db.expire_all();self.assertTrue(self.db.query(InterestedFixture).filter_by(user_id=self.reg.user_id,fixture_id=self.fixture.fixture_id).one().going)
 def test_competing_creates_do_not_overwrite_winner(self):
  fid=self.fixture.fixture_id
  def write(going):
   with TestClient(app)as client:return client.post(f"/fixtures/{fid}/going",headers={"Authorization":"Bearer synthetic"},json={"going":going,"create_only":True}).status_code
  with ThreadPoolExecutor(max_workers=2)as pool:codes=list(pool.map(write,[True,False]))
  self.assertEqual(sorted(codes),[200,409]);self.db.expire_all();self.assertEqual(self.db.query(InterestedFixture).filter_by(user_id=self.reg.user_id,fixture_id=fid).count(),1)
 def test_original_registered_toggle_is_unchanged(self):
  self.send(False)
  r=self.client.put(f"/fixtures/{self.fixture.fixture_id}/going",headers={"Authorization":"Bearer synthetic"},json={"going":True})
  self.assertEqual(r.status_code,200);self.assertTrue(r.json()["going"])
 def test_openapi_explicitly_advertises_guard(self):
  prop=self.client.get('/openapi.json').json()['components']['schemas']['GoingUpdate']['properties']['create_only'];self.assertEqual(prop['type'],'boolean');self.assertFalse(prop['default'])

 def test_guarded_method_requires_registered_identity(self):
  self.client.cookies.set('terrace_session',self.cookie);before=self.counts()
  r=self.client.post(f"/fixtures/{self.fixture.fixture_id}/going",json={"going":True})
  self.assertEqual(r.status_code,401);self.assertEqual(self.counts(),before)
 def test_guard_cannot_be_disabled_by_request_body(self):
  self.send(False)
  r=self.client.post(f"/fixtures/{self.fixture.fixture_id}/going",headers={"Authorization":"Bearer synthetic"},json={"going":True,"create_only":False})
  self.assertEqual(r.status_code,409)
