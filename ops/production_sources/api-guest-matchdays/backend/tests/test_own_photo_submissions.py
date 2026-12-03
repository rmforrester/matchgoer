import unittest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi import HTTPException
import backend.tests.test_terraces_b1 as b1
from models import TerracePhoto as Photo, TerracePhotoEvent as Event
import terraces_service as service
import terraces_api

class OwnPhotoSubmissionsTests(unittest.TestCase):
    setUp=b1.PhotoB1Tests.setUp
    tearDown=b1.PhotoB1Tests.tearDown
    submit=b1.PhotoB1Tests.submit

    def page(self, **kw):return service.own_photo_page(self.db,'Bearer synthetic',**kw)

    def test_empty_does_not_write_or_sign_storage(self):
        before=self.db.query(Event).count()
        self.assertEqual(self.page(),{'photos':[],'next_before_id':None})
        self.assertEqual(self.db.query(Event).count(),before)
        self.assertEqual(self.storage.puts,0)

    def test_owner_projection_covers_moderation_and_processing_without_private_metadata(self):
        first=self.submit('first')['photo_id'];row=self.db.get(Photo,first)
        self.assertEqual(self.page()['photos'][0]['status'],'PENDING')
        service.approve(self.db,'Bearer synthetic',first)
        self.assertTrue(self.page()['photos'][0]['is_public'])
        row.dispute_reason='PRIVATE MODERATOR HOLD';self.db.flush()
        self.assertFalse(self.page()['photos'][0]['is_public'])
        self.assertNotIn('PRIVATE MODERATOR HOLD',str(self.page()))
        row.dispute_reason=None;self.db.flush()
        second=self.submit('second')['photo_id'];service.reject(self.db,'Bearer synthetic',second,'ADMIN ONLY')
        rows=self.page()['photos'];self.assertEqual(rows[0]['status'],'REJECTED')
        self.assertNotIn('ADMIN ONLY',str(rows))
        for x in rows:self.assertEqual(set(x),{'photo_id','venue_id','venue_name','submitted_at','status','upload_state','is_public'})
        self.db.query(Event).filter(Event.photo_id==first,Event.event_type=='STORAGE_READY').delete();self.db.flush()
        rows=self.page()['photos'];self.assertEqual(rows[1]['upload_state'],'incomplete');self.assertFalse(rows[1]['is_public'])
        service.remove(self.db,self.storage,'Bearer synthetic',first)
        self.assertEqual(self.page()['photos'][1]['status'],'REMOVED')

    def test_other_users_history_never_leaks_even_for_public_approved_photo(self):
        identifier=self.submit()['photo_id'];service.approve(self.db,'Bearer synthetic',identifier)
        self.provider.subject=str(self.other.user_id)
        self.assertEqual(self.page()['photos'],[])
        self.provider.subject=str(self.owner.user_id)
        self.assertEqual([p['photo_id']for p in self.page()['photos']],[identifier])

    def test_guest_or_missing_mapping_rejected(self):
        for uid in [self.guest.user_id,99999999]:
            self.provider.subject=str(uid)
            with self.assertRaises(HTTPException)as ctx:self.page()
            self.assertEqual(ctx.exception.status_code,403)

    def test_bounded_pagination_and_read_after_moderation(self):
        first=self.submit('first')['photo_id'];second=self.submit('second')['photo_id']
        a=self.page(limit=1);self.assertEqual(a['next_before_id'],second)
        b=self.page(limit=1,before_id=a['next_before_id']);self.assertEqual([x['photo_id']for x in b['photos']],[first])
        service.reject(self.db,'Bearer synthetic',first,'private note')
        self.assertEqual(self.page(limit=1,before_id=second)['photos'][0]['status'],'REJECTED')

    def test_http_route_derives_owner_from_auth_not_untrusted_user_id(self):
        identifier=self.submit()['photo_id'];app=FastAPI();app.include_router(terraces_api.router)
        with patch('terraces_api.transaction',side_effect=lambda action:action(self.db)):
            with TestClient(app)as client:
                response=client.get('/terraces/my/photos',headers={'Authorization':'Bearer synthetic'},params={'user_id':self.other.user_id})
                self.assertEqual(response.status_code,200);self.assertEqual(response.headers['cache-control'],'no-store')
                self.assertEqual(response.json()['photos'][0]['photo_id'],identifier)
                self.provider.subject=str(self.other.user_id)
                response=client.get('/terraces/my/photos',headers={'Authorization':'Bearer synthetic'},params={'user_id':self.owner.user_id})
                self.assertEqual(response.json()['photos'],[])
                self.assertEqual(client.get('/terraces/my/photos?limit=1000').status_code,422)
                with patch('terraces.verify_claim_provider_identity',side_effect=HTTPException(401,'Authentication required')):
                    self.assertEqual(client.get('/terraces/my/photos').status_code,401)
