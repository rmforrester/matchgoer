import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from backend.tests.test_guest_discovery import GuestDiscoveryTests
from database import SessionLocal
from models import InterestedFixture, VenueVisit
from main import app

class GuestPlanConversionTests(GuestDiscoveryTests):
 def test_build18_legacy_cookie_can_still_save_and_change_going(self):
  self.client.cookies.set('terrace_session',self.cookie);fid=self.fixture.fixture_id
  result=self.client.post(f'/fixtures/{fid}/interested');self.assertEqual(result.status_code,200,result.text)
  result=self.client.put(f'/fixtures/{fid}/going',json={'going':True});self.assertEqual(result.status_code,200,result.text)
  self.db.expire_all();saved=self.db.query(InterestedFixture).filter_by(user_id=self.legacy.user_id,fixture_id=fid).one();self.assertTrue(saved.going)
 def test_direct_going_creates_interest_atomically_and_repeats_without_duplicates(self):
  fid=self.fixture.fixture_id;h={'Authorization':'Bearer synthetic'}
  for _ in range(2):
   result=self.client.put(f'/fixtures/{fid}/going',headers=h,json={'going':True})
   self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json(),dict(fixture_id=fid,interested=True,going=True))
  self.db.expire_all();self.assertEqual(self.db.query(InterestedFixture).filter_by(user_id=self.reg.user_id,fixture_id=fid).count(),1)
 def test_going_missing_fixture_does_not_create_partial_interest(self):
  before=self.counts();result=self.client.put('/fixtures/2147483000/going',headers={'Authorization':'Bearer synthetic'},json={'going':True});self.assertEqual(result.status_code,404);self.assertEqual(self.counts(),before)
 def test_going_attendance_conflict_does_not_create_partial_interest(self):
  fid=self.past.fixture_id
  self.db.add(VenueVisit(user_id=self.reg.user_id,venue_id=self.venue.venue_id,fixture_id=fid));self.db.commit();before=self.counts()
  result=self.client.put(f'/fixtures/{fid}/going',headers={'Authorization':'Bearer synthetic'},json={'going':True});self.assertEqual(result.status_code,409,result.text);self.assertEqual(self.counts(),before)
 def test_going_commit_failure_rolls_back_interest(self):
  db=SessionLocal();fid=self.fixture.fixture_id;before=self.counts()
  with patch('main.SessionLocal',return_value=db),patch.object(db,'commit',side_effect=RuntimeError('synthetic commit failure')):
   with TestClient(app,raise_server_exceptions=False) as client:
    result=client.put(f'/fixtures/{fid}/going',headers={'Authorization':'Bearer synthetic'},json={'going':True});self.assertEqual(result.status_code,500)
  self.assertEqual(self.counts(),before)
 def test_concurrent_going_retries_create_one_plan(self):
  fid=self.fixture.fixture_id
  def write(_):
   with TestClient(app) as client:return client.put(f'/fixtures/{fid}/going',headers={'Authorization':'Bearer synthetic'},json={'going':True}).status_code
  with ThreadPoolExecutor(max_workers=2) as pool:self.assertEqual(list(pool.map(write,range(2))),[200,200])
  self.db.expire_all();self.assertEqual(self.db.query(InterestedFixture).filter_by(user_id=self.reg.user_id,fixture_id=fid).count(),1)
 def test_going_false_still_requires_existing_interest(self):
  before=self.counts();result=self.client.put(f'/fixtures/{self.fixture.fixture_id}/going',headers={'Authorization':'Bearer synthetic'},json={'going':False});self.assertEqual(result.status_code,404);self.assertEqual(self.counts(),before)
