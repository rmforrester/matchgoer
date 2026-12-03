from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs
import ast,json,threading,re,time,base64,sys
from playwright.sync_api import sync_playwright,expect
W=Path(__file__).resolve().parents[2];O=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else W/'reports/auth-entry-capability';O.mkdir(parents=True,exist_ok=True);D=W/'mobile-spike/dist';shots=O/'screenshots';shots.mkdir(exist_ok=True)
init='localStorage.setItem(\'matchgoer.analytics-consent.v1\',\'rejected\');window.__geoCalls=0;window.__browserGeoCalls=0;window.__locationMode=\'allow\';Object.defineProperty(navigator,\'geolocation\',{value:{getCurrentPosition:()=>{window.__browserGeoCalls++;throw new Error(\'Unexpected WebKit geolocation\');}}});window.CapacitorCustomPlatform={name:\'ios\'};window.Capacitor={PluginHeaders:[{name:\'MatchgoerLocation\',methods:[{name:\'getCurrentPosition\',rtype:\'promise\'}]},{name:\'MatchgoerAuth\',methods:[{name:\'getPendingReturn\',rtype:\'promise\'},{name:\'addListener\',rtype:\'callback\'},{name:\'removeListener\',rtype:\'callback\'}]},{name:\'MatchgoerAnalytics\',methods:[{name:\'setState\',rtype:\'promise\'},{name:\'logEvent\',rtype:\'promise\'}]}],nativeCallback:()=> \'synthetic\',nativePromise:async(name,method,options)=>{if(name===\'MatchgoerLocation\'){window.__geoCalls++;window.__geoOptions=options;if(window.__locationMode===\'denied\')throw {code:\'PERMISSION_DENIED\'};return {coords:{latitude:51.5,longitude:-0.12,accuracy:1000},timestamp:Date.now()};}return {enabled:false,recorded:false,consent:options?.consent??"rejected"};}};'
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*a,**kw):super().__init__(*a,directory=str(D),**kw)
 def do_GET(self):
  if self.path=='/test-photo.png':
   image=b'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="360"><rect width="600" height="360" fill="#174a32"/><path d="M60 300 L540 300 L460 80 L140 80 Z M300 300 V80 M100 190 H500" fill="none" stroke="#faf8f2" stroke-width="3"/><text x="300" y="340" text-anchor="middle" fill="#faf8f2" font-family="Arial">Synthetic test photo</text></svg>'
   self.send_response(200);self.send_header('Content-Type','image/svg+xml');self.end_headers();self.wfile.write(image);return
  if not(D/self.path.split('?')[0].lstrip('/')).is_file():self.path='/index.html'
  super().do_GET()
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);origin='http://127.0.0.1:'+str(server.server_address[1]);threading.Thread(target=server.serve_forever,daemon=True).start()
results=[];errors=[]
def session(subject='11111111-1111-4111-8111-111111111111'):
 user=dict(id=subject,aud='authenticated',role='authenticated',email='synthetic@example.test',email_confirmed_at='2026-12-01T12:00:00Z',is_anonymous=False,app_metadata=dict(provider='email',providers=['email']),user_metadata={},identities=[],created_at='2026-12-01T12:00:00Z')
 b64=lambda v:base64.urlsafe_b64encode(json.dumps(v).encode()).decode().rstrip('=')
 token=b64(dict(alg='HS256',typ='JWT'))+'.'+b64(dict(sub=subject,exp=int(time.time())+3600,iat=int(time.time()),aud='authenticated',role='authenticated'))+'.synthetic'
 return dict(access_token=token,refresh_token='synthetic-refresh',expires_in=3600,expires_at=int(time.time())+3600,token_type='bearer',user=user)
key='sb-xqnjayincslrlyfuvdys-auth-token';planKey='matchgoer.guest-plans.v1';s=session();other=session('22222222-2222-4222-8222-222222222222')
def fixture(i):return dict(fixture_id=i,fixture_date='2026-12-20T15:00:00Z',home_team=f'Home {i}',away_team=f'Away {i}',home_team_id=100+i,away_team_id=200+i,league_name='Synthetic League',league_id=1,venue_id=101,venue_name='Test Ground',venue_city='London',latitude=51.5,longitude=-.12,distance_miles=1,review_count=0,open_to_meet_count=0,home_goals=None,away_goals=None,away_day_score=None,atmosphere_score=None,recommend_percentage=None,lead_decision_reason=None,decision_reasons=[],highlight_eligible=False,status='NS',venue_timezone='Europe/London',going=False)
class Scenario:
 def __init__(self,browser,width,role):
  self.role=role;self.width=width;self.writes=[];self.requests=[];self.saved=set();self.going=set();self.pending=[301,302,303];self.fail=False;self.errors=[];self.defer=False;self.deferred=None
  self.ctx=browser.new_context(viewport=dict(width=width,height=844),is_mobile=True,has_touch=True);self.ctx.add_init_script(init)
  if role!='guest':self.ctx.add_init_script(f'localStorage.setItem({json.dumps(key)},{json.dumps(json.dumps(s))});')
  self.ctx.route('**/*',self.route);self.page=self.ctx.new_page();self.page.set_default_timeout(12000);self.page.on('pageerror',lambda e:self.errors.append(str(e)))
 def route(self,r):
  req=r.request;u=urlsplit(req.url)
  if u.netloc==urlsplit(origin).netloc:return r.continue_()
  headers={'Access-Control-Allow-Origin':origin,'Access-Control-Allow-Credentials':'true','Access-Control-Allow-Headers':'*','Access-Control-Allow-Methods':'*'}
  if req.method=='OPTIONS':return r.fulfill(status=204,headers=headers)
  auth=req.headers.get('authorization','');registered=auth.startswith('Bearer ');self.requests.append((req.method,u.path))
  data=[];status=200
  if req.method not in ['GET','HEAD']:
   self.writes.append(dict(path=u.path,method=req.method,registered=registered))
   if not registered:return r.fulfill(status=401,headers=headers,json={})
   if re.fullmatch(r'/fixtures/\d+/(interested|going)',u.path):
    fid=int(u.path.split('/')[2]);self.saved.add(fid)
    if u.path.endswith('/going'):self.going.add(fid)
    if self.fail:self.fail=False;return r.fulfill(status=500,headers=headers,json={})
    data=dict(fixture_id=fid,interested=True,going=fid in self.going)
    if self.defer:self.defer=False;self.deferred=(r,headers,data);return
   elif re.fullmatch(r'/terraces/moderator/photos/\d+/(approve|reject)',u.path):
    pid=int(u.path.split('/')[4]);self.pending.remove(pid);data=dict(photo_id=pid,status='APPROVED'if u.path.endswith('/approve')else'REJECTED')
   elif u.path=='/profile':data=dict(display_name=json.loads(req.post_data)['display_name'],username=None,profile_complete=True)
   else:return r.fulfill(status=403,headers=headers,json={})
   return r.fulfill(status=status,headers=headers,json=data)
  if 'tile'in u.netloc:return r.fulfill(status=200,content_type='image/png',body=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg=='))
  if u.path=='/session':data=dict(user_id=1 if registered else None,anonymous=not registered,anonymous_activity=False,audience_class='external'if registered else'unclassified')
  elif u.path=='/profile':data=dict(display_name='A long Matchgoer display name for mobile',username=None,profile_complete=True)
  elif u.path.endswith('/user'):data=s['user']
  elif u.path=='/terraces/moderator/photos':
   if self.role!='admin':status=403;data={}
   else:data=dict(photos=[dict(photo_id=i,status='PENDING',upload_state='ready',venue_id=101,venue_name='A Very Long Football Ground Name to Check Mobile Wrapping',home_team='Home Team',away_team='Away Team',match_date='2026-11-29',submitted_at='2026-12-01T12:00:00Z',caption='The terrace on a matchday',display_name='Synthetic contributor',image_url=origin+'/test-photo.png')for i in self.pending],pending_count=len(self.pending),next_id=None)
  elif u.path in ['/terraces/moderator/reports','/moderator/tips']:data=dict(reports=[],pending_count=0)if self.role=='admin'else{};status=200 if self.role=='admin' else 403
  elif u.path=='/terraces/my/photos':data=dict(photos=[dict(photo_id=i,venue_id=101,venue_name='A Very Long Football Ground Name to Check Mobile Wrapping',submitted_at='2026-12-01T12:00:00Z',status=state,upload_state=upload,is_public=public)for i,(state,upload,public)in enumerate([('PENDING','incomplete',False),('PENDING','ready',False),('APPROVED','ready',True),('REJECTED','ready',False),('REMOVED','ready',False)],1)],next_before_id=None)
  elif u.path=='/nearby':data=[fixture(i)for i in [1,2,3,4]];headers.update({'x-total-matches':'4','Access-Control-Expose-Headers':'x-total-matches'})
  elif u.path=='/interested':data=[fixture(i)for i in self.saved]
  elif re.fullmatch(r'/fixtures/\d+/social',u.path):
   fid=int(u.path.split('/')[2]);data=dict(fixture=fixture(fid),terrace_rating=None,recommend_percentage=None,decision_reasons=[],highlight_eligible=False,ticket_action=dict(label='Ticket info',url='https://official.example.test/tickets',source_label='Official club'),ticket_guidance=None,interested=registered and fid in self.saved,going=registered and fid in self.going,open_to_meet=False,open_to_meet_count=0,profile=None,own_review=None,own_attendance=dict(attended=False,visit_id=None),board_closed=False,posts=[])
  elif u.path.endswith('/know'):data=dict(fixture_id=1,team_id=101,venue_id=101,club_venue_id=1,club=[],supporters=[],matchday=[],dont_miss=[],before_match=[],good_to_know=[])
  elif u.path=='/terraces/photos':data=dict(photos=[],next_cursor=None)
  elif u.path.endswith('/photos'):data=[]
  return r.fulfill(status=status,headers=headers,json=data)
 def go(self,path):self.page.goto(origin+path)
 def shot(self,name):
  self.page.wait_for_timeout(100);assert self.page.locator('body').evaluate('(e)=>e.scrollWidth<=innerWidth'),name
  self.page.screenshot(path=str(shots/f'{name}-{self.width}.png'),full_page=True)
 def close(self):assert not self.errors,self.errors;self.ctx.close()
bridge='''window.__providerMode='success';window.__providerCalls=[];const original=window.Capacitor.nativePromise;
window.Capacitor.nativeCallback=(name,method,options,callback)=>{if(name==='MatchgoerAuth'&&method==='addListener'&&options.eventName==='authReturn')window.__authReturn=callback;return 'synthetic';};
window.Capacitor.nativePromise=async(name,method,options)=>{
 if(name==='MatchgoerAuth'&&(method==='authenticate'||method==='signInWithApple')){
  const provider=method==='authenticate'?'google':'apple';window.__providerCalls.push({provider,url:options?.url});
  if(window.__providerMode==='cancel')throw {code:'USER_CANCELLED'};
  if(window.__providerMode==='failure')throw {code:'SYNTHETIC_PROVIDER_FAILURE'};
  if(provider==='apple')return {identityToken:'synthetic-apple-id-token',nonce:'synthetic-raw-nonce'};
  return {url:'com.matchgoer.app://auth/callback?code=synthetic-google-code'};
 }
 return original(name,method,options);
};window.Capacitor.PluginHeaders.find(p=>p.name==='MatchgoerAuth').methods.push({name:'authenticate',rtype:'promise'},{name:'signInWithApple',rtype:'promise'});'''
class AuthScenario(Scenario):
 def __init__(self,browser,width,provider):
  self.provider=provider;self.registered=False;self.auth_calls=[];self.session_reads=[];self.claims=0;self.signup_failure=False
  super().__init__(browser,width,'guest');self.ctx.add_init_script(bridge)
 def route(self,r):
  req=r.request;u=urlsplit(req.url);q=parse_qs(u.query)
  if u.netloc==urlsplit(origin).netloc:return r.continue_()
  headers={'Access-Control-Allow-Origin':origin,'Access-Control-Allow-Credentials':'true','Access-Control-Allow-Headers':'*','Access-Control-Allow-Methods':'*'}
  if req.method=='OPTIONS':return r.fulfill(status=204,headers=headers)
  if u.path=='/session':
   self.session_reads.append(q);assert q.get('create')==['false']or req.headers.get('authorization'),'ANONYMOUS_SESSION_CREATION'
   if req.headers.get('authorization')and not self.registered:return r.fulfill(status=403,headers=headers,json={'detail':{'code':'IDENTITY_NOT_LINKED'}})
   return r.fulfill(headers=headers,json=dict(user_id=1 if self.registered else None,anonymous=not self.registered,anonymous_activity=False,audience_class='external'if self.registered else'unclassified'))
  if u.path=='/account/conversion-handoff':raise AssertionError('New guest must not issue a legacy anonymous handoff')
  if u.path=='/account/claim':
   assert req.headers.get('authorization')=='Bearer '+s['access_token'];assert json.loads(req.post_data)=={'handoff_token':None};self.registered=True;self.claims+=1
   return r.fulfill(headers=headers,json=dict(claimed=True,idempotent=False,profile_complete=True))
  if u.path=='/account/context':return r.fulfill(headers=headers,json=dict(anonymous_activity=False,profile_complete=True))
  if u.path=='/auth/v1/signup':
   body=json.loads(req.post_data);assert q.get('redirect_to')==['https://beta.matchgoer.com/auth/verified'];assert body.get('code_challenge')and body.get('code_challenge_method')=='s256';self.auth_calls.append('existing_email_signup')
   if self.signup_failure:return r.fulfill(status=400,headers=headers,json={'code':'weak_password','msg':'Synthetic failure'})
   user={**s['user'],'email_confirmed_at':None,'identities':[{}]};return r.fulfill(headers=headers,json={'user':user,'session':None})
  if u.path=='/auth/v1/token':
   body=json.loads(req.post_data)
   if self.provider=='apple':assert q.get('grant_type')==['id_token']and body['provider']=='apple'and body['id_token']=='synthetic-apple-id-token'and body['nonce']=='synthetic-raw-nonce'
   else:assert q.get('grant_type')==['pkce']and body.get('code_verifier')and body.get('auth_code')=='synthetic-'+self.provider+'-code'
   self.auth_calls.append('existing_'+self.provider+'_exchange');return r.fulfill(headers=headers,json=s)
  return super().route(r)
 def choice(self,status):
  self.go('/fixture/1');p=self.page;label='INTERESTED'if status=='interested'else'GOING';p.get_by_role('button',name=label,exact=True).click();p.get_by_role('dialog').get_by_role('button',name='KEEP MY MATCHDAY').click();gate=p.get_by_role('dialog',name='KEEP YOUR MATCHDAY',exact=True);expect(gate).to_be_visible();assert not self.writes and not self.claims;return gate
 def succeed(self,status):
  gate=self.choice(status);p=self.page;self.shot('context-auth-'+self.provider+'-'+status)
  if self.provider=='email':
   gate.get_by_role('link',name='CONTINUE WITH EMAIL',exact=True).click();p.get_by_role('textbox',name='Email',exact=True).fill('synthetic@example.test');p.locator('input[type=password]').fill('Synthetic-only-password9');p.get_by_role('button',name='Create free account',exact=True).click();expect(p.get_by_role('heading',name='CHECK YOUR EMAIL',exact=True)).to_be_visible();assert not self.writes and not self.claims
   p.evaluate("window.__authReturn({url:'com.matchgoer.app://auth/callback?flow=signup&code=synthetic-email-code'})");expect(p.get_by_role('heading',name='EMAIL VERIFIED',exact=True)).to_be_visible();assert not self.writes,'Email verified UI must be preserved before intent transfer';p.get_by_role('button',name='Continue →',exact=True).click()
  else:gate.get_by_role('button',name='Continue with '+self.provider.title(),exact=True).click()
  expect(p).to_have_url(origin+'/fixture/1');wanted='GOING ✓'if status=='going'else'REMOVE FROM MY MATCHDAYS';expect(p.get_by_role('button',name=wanted,exact=True)).to_have_attribute('aria-pressed','true');p.wait_for_function('(k)=>JSON.parse(localStorage.getItem(k)||"[]").length===0',arg=planKey)
  assert len(self.writes)==1 and self.writes[0]['path']=='/fixtures/1/'+status;assert self.claims==1 and len(self.saved)==1
  if self.provider!='email':assert p.evaluate('window.__providerCalls')[0]['provider']==self.provider
  p.reload();expect(p.get_by_role('button',name=wanted,exact=True)).to_have_attribute('aria-pressed','true');assert len(self.writes)==1
  self.close()

class EntryScenario(AuthScenario):
 def route(self,r):
  u=urlsplit(r.request.url);q=parse_qs(u.query)
  if u.path=="/auth/v1/token" and q.get("grant_type")==["password"]:
   self.auth_calls.append("existing_email_password")
   return r.fulfill(headers={"Access-Control-Allow-Origin":origin,"Access-Control-Allow-Credentials":"true","Access-Control-Allow-Headers":"*"},json=s)
  return super().route(r)
 def enter(self,entry):
  p=self.page;self.go('/');p.get_by_role('link',name='Account',exact=True).click();expect(p.get_by_role('heading',name='ACCOUNT',exact=True)).to_be_visible()
  if entry in ['account_signin','account_create_link']:
   p.get_by_role('link',name='SIGN IN',exact=True).click();expect(p.get_by_role('heading',name='Sign in',exact=True)).to_be_visible()
   if entry=='account_create_link':p.get_by_role('link',name=re.compile('^Create a free account')).click();expect(p.get_by_role('heading',name='Create your free account',exact=True)).to_be_visible()
  elif entry=='account_create':p.get_by_role('link',name='CONTINUE WITH EMAIL',exact=True).click();expect(p.get_by_role('heading',name='Create your free account',exact=True)).to_be_visible()
  elif entry in ['interested','going']:self.choice(entry)
  elif entry=='third_view':
   for fid in [1,2,3]:self.go('/fixture/'+str(fid));expect(p.get_by_role('heading',level=1)).to_be_visible();p.wait_for_timeout(70)
   p.get_by_role('complementary',name='Make Matchgoer yours').get_by_role('link',name='CREATE FREE ACCOUNT',exact=True).click();expect(p.get_by_role('heading',name='Create your free account',exact=True)).to_be_visible()
  elif entry=='verification_signin':
   p.evaluate("window.__authReturn({url:'com.matchgoer.app://auth/callback?flow=signup&action=signin'})");expect(p.get_by_role('heading',name='Sign in',exact=True)).to_be_visible()
  p.wait_for_timeout(150)

out=[]
try:
 with sync_playwright()as pw:
  browser=pw.chromium.launch(channel='msedge',headless=True)
  for width,height in [(390,844),(320,568)]:
   for entry in ['account_signin','account_create','account_create_link','interested','going','third_view','verification_signin']:
    t=EntryScenario(browser,width,'email');p=t.page;p.set_viewport_size({'width':width,'height':height});t.enter(entry)
    apple=p.get_by_role('button',name='Continue with Apple',exact=True);google=p.get_by_role('button',name='Continue with Google',exact=True);expect(apple).to_be_visible();expect(google).to_be_visible();assert apple.count()==google.count()==1
    if entry not in ['interested','going']:
     email=p.locator('input[type=email]');expect(email).to_be_visible();nav=p.locator('.native-tabs').bounding_box();a=apple.bounding_box();g=google.bounding_box();assert a['y']>=0 and a['y']+a['height']<=nav['y'] and g['y']+g['height']<=nav['y'],(entry,width,a,g,nav);assert g['y']<email.bounding_box()['y']
    else:expect(p.get_by_role('link',name='CONTINUE WITH EMAIL',exact=True)).to_be_visible()
    t.shot('capability-'+entry)
    p.evaluate("window.__providerMode='cancel'");apple.click();expect(p.get_by_text('Apple sign-in cancelled. Your saved history remains unchanged.',exact=True)).to_be_visible();google.click();expect(p.get_by_text('Google sign-in was cancelled. You can try again or use email and password. Your saved history remains unchanged.',exact=True)).to_be_visible();assert [x['provider']for x in p.evaluate('window.__providerCalls')]==['apple','google'];assert not t.writes and not t.claims
    if entry in ['interested','going']:p.get_by_role('link',name='CONTINUE WITH EMAIL',exact=True).click()
    p.get_by_role('textbox',name='Email',exact=True).fill('synthetic@example.test');p.locator('input[type=password]').fill('Synthetic-only-password9')
    if urlsplit(p.url).path=='/signin':p.get_by_role('button',name='Sign in',exact=True).click();p.wait_for_timeout(250);assert 'existing_email_password'in t.auth_calls
    else:p.get_by_role('button',name='Create free account',exact=True).click();expect(p.get_by_role('heading',name='CHECK YOUR EMAIL',exact=True)).to_be_visible();assert 'existing_email_signup'in t.auth_calls
    out.append(dict(entry=entry,width=width,height=height,apple_rendered_and_existing_bridge_called=True,google_rendered_and_existing_pkce_browser_called=True,email_existing_action_called=True,social_first=True,production_requests=0,passed=True));t.close()
  browser.close()
finally:server.shutdown();(O/'auth-entry-capabilities.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
print(json.dumps({'scenarios':len(out),'passed':len(out),'production_requests':0}))
