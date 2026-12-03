import unittest,json,threading,time
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
import jwt,identity
from identity import SupabaseAuthConfig
class JwksReleaseTests(unittest.TestCase):
 def setUp(self):
  self.key=rsa.generate_private_key(public_exponent=65537,key_size=2048);self.second=rsa.generate_private_key(public_exponent=65537,key_size=2048);self.hits=0
  def jwk(k,kid):
   x=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(k.public_key()));x.update(kid=kid,use='sig',alg='RS256');return x
  self.keys=[jwk(self.key,'first')];self.rotation=jwk(self.second,'second');owner=self
  class Handler(BaseHTTPRequestHandler):
   def do_GET(s):
    owner.hits+=1;s.send_response(200);s.send_header('Content-Type','application/json');s.end_headers();s.wfile.write(json.dumps({'keys':owner.keys}).encode())
   def log_message(self,*a):pass
  self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=self.server.serve_forever,daemon=True).start();self.config=SupabaseAuthConfig(True,'https://audit.example.test/auth/v1','authenticated',f'http://127.0.0.1:{self.server.server_port}/jwks',1,300);identity._jwks_clients.clear()
 def tearDown(self):self.server.shutdown();self.server.server_close();identity._jwks_clients.clear()
 def token(self,kid='first',key=None,exp=None):return jwt.encode({'sub':'release-test','iss':self.config.issuer,'aud':self.config.audience,'exp':exp or int(time.time())+120},key or self.key,algorithm='RS256',headers={'kid':kid})
 def verify(self,t):return identity._verified_provider_identity(t,self.config)
 def test_repeated_unknown_kids_only_one_cold_fetch(self):
  for kid in ['unknown']*5+['other-unknown']*5:
   with self.assertRaises(HTTPException):self.verify(self.token(kid))
  self.assertEqual(self.hits,1)
 def test_valid_token_and_repeated_validation_use_cache(self):
  self.assertEqual(self.verify(self.token()),(self.config.issuer,'release-test'));self.verify(self.token());self.assertEqual(self.hits,1)
 def test_rotation_refreshes_after_supported_cooldown(self):
  self.verify(self.token());self.keys.append(self.rotation)
  with self.assertRaises(HTTPException):self.verify(self.token('second',self.second))
  self.assertEqual(self.hits,1);later=time.monotonic()+31
  with patch('jwt.jwks_client.time.monotonic',return_value=later):self.verify(self.token('second',self.second))
  self.assertEqual(self.hits,2)
 def test_expired_token_rejected(self):
  with self.assertRaises(HTTPException)as e:self.verify(self.token(exp=int(time.time())-300))
  self.assertEqual(e.exception.detail['code'],'TOKEN_EXPIRED')
 def test_malformed_token_rejected_without_fetch(self):
  with self.assertRaises(HTTPException):self.verify('not.a.token')
  self.assertEqual(self.hits,0)
 def test_oversized_token_rejected_without_fetch(self):
  with self.assertRaises(HTTPException):self.verify('x'*8193)
  self.assertEqual(self.hits,0)
