"""Discover date/location and signup-copy regressions; all hosted HTTP is mocked."""
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs
from datetime import datetime,timezone
import argparse,json,threading
from playwright.sync_api import sync_playwright,expect

W=Path(__file__).resolve().parents[2];D=W/'mobile-spike/dist'
parser=argparse.ArgumentParser();parser.add_argument('--baseline',action='store_true');args=parser.parse_args()
O=W/'reports/ios-0.1.1-guest-account-copy-20261116';O.mkdir(exist_ok=True)
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw):super().__init__(*a,directory=str(D),**kw)
    def do_GET(self):
        if not (D/self.path.split('?')[0].lstrip('/')).is_file():self.path='/index.html'
        super().do_GET()
    def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);origin='http://127.0.0.1:'+str(server.server_address[1]);threading.Thread(target=server.serve_forever,daemon=True).start()
init="""localStorage.setItem('matchgoer.analytics-consent.v1','rejected');window.__geoCalls=0;Object.defineProperty(navigator,'geolocation',{value:{getCurrentPosition:cb=>{window.__geoCalls++;cb({coords:{latitude:51.5,longitude:-0.12}})}}});window.CapacitorCustomPlatform={name:'ios'};window.Capacitor={PluginHeaders:[{name:'MatchgoerAuth',methods:[{name:'getPendingReturn',rtype:'promise'},{name:'addListener',rtype:'callback'},{name:'removeListener',rtype:'callback'}]},{name:'MatchgoerAnalytics',methods:[{name:'setState',rtype:'promise'},{name:'logEvent',rtype:'promise'}]}],nativeCallback:()=> 'synthetic',nativePromise:async()=>({enabled:false,recorded:false})};"""
reminder="Check your inbox for your verification email. If you don't see it, check your spam or junk folder."
results=[]

try:
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='msedge',headless=True)
        cases=[('dismiss',320,568),('dismiss',375,667),('dismiss',390,844),('dismiss',430,932),('signup',390,844),('signin',390,844),('failed-save',390,844)]
        for case,width,height in cases:
            context=browser.new_context(viewport={'width':width,'height':height},is_mobile=True,has_touch=True,timezone_id='America/New_York');context.add_init_script(init)
            page=context.new_page();page.set_default_timeout(10000);page.clock.install(time=datetime(2026,11,16,17,tzinfo=timezone.utc))
            state={'saved':False,'going':False};writes=[];errors=[];remote=[];page.on('pageerror',lambda e:errors.append(str(e)))
            fixture=dict(fixture_id=1,fixture_date='2026-11-21T15:00:00Z',home_team='Home 1',away_team='Away 1',league_name='Synthetic League',league_id=1,venue_id=101,venue_name='Test Ground',venue_city='Test City',latitude=51.5,longitude=-.12,distance_miles=1,review_count=0,open_to_meet_count=0,home_goals=None,away_goals=None,away_day_score=None,atmosphere_score=None,recommend_percentage=None,lead_decision_reason=None,decision_reasons=[],highlight_eligible=False,status='NS',venue_timezone='Europe/London',going=False)
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc==urlsplit(origin).netloc:return r.continue_()
                remote.append(u.netloc+u.path)
                headers={'Access-Control-Allow-Origin':origin,'Access-Control-Allow-Credentials':'true','Access-Control-Allow-Headers':'*','Access-Control-Allow-Methods':'*'}
                if r.request.method=='OPTIONS':return r.fulfill(status=204,headers=headers)
                if 'tile'in u.netloc:return r.fulfill(status=200,content_type='image/png',body=__import__('base64').b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg=='))
                data={}
                if u.path=='/nearby':data=[fixture];headers.update({'x-total-matches':'1','Access-Control-Expose-Headers':'x-total-matches'})
                elif u.path=='/session':data={'anonymous':True,'anonymous_activity':state['saved'],'user_id':None,'audience_class':'unclassified'}
                elif u.path=='/fixtures/1/interested'and r.request.method=='POST':
                    writes.append('save')
                    if case=='failed-save':return r.fulfill(status=500,headers=headers,content_type='application/json',body='{}')
                    state['saved']=True;data={'success':True}
                elif u.path=='/interested':data=[{**fixture,'going':state['going']}]if state['saved']else []
                elif u.path=='/fixtures/1/going'and r.request.method in ('POST','PATCH'):
                    writes.append('going');state['going']=True;data={'success':True,'going':True}
                elif u.path in ['/leagues','/my-grounds','/visited-venues','/visited-venue-ids']or u.path.endswith('/tips'):data=[]
                elif u.path=='/terraces/photos':data={'photos':[],'next_cursor':None}
                return r.fulfill(headers=headers,content_type='application/json',body=json.dumps(data))
            context.route('**/*',route)
            page.goto(origin+'/');page.get_by_role('button',name='Find football near me this weekend',exact=True).click()
            page.get_by_role('button',name='Add Home 1 versus Away 1 to My Matchdays',exact=True).first.click()
            modal=page.get_by_role('dialog',name='MATCHDAY SAVED!',exact=True)
            if case=='failed-save':
                expect(page.get_by_role("alert").filter(has_text="We couldn't confirm your saved matchdays.")).to_be_visible();expect(modal).to_have_count(0);assert not state['saved']
            else:
                expect(modal).to_be_visible();assert writes==['save']and state['saved']
                expect(modal.get_by_text('Nice one. Your matchday is saved for now.',exact=True)).to_be_visible()
                expect(modal.get_by_text("Create a free account to keep your matchdays, track the grounds you've visited and build your football history.",exact=True)).to_be_visible()
                assert 'browser'not in modal.inner_text().lower()
                primary=modal.get_by_role('link',name=__import__('re').compile(r'^KEEP MY MATCHDAYS . FREE$'))
                signin=modal.get_by_role('link',name='SIGN IN',exact=True);dismiss=modal.get_by_role('button',name='MAYBE LATER',exact=True)
                assert urlsplit(primary.get_attribute('href')).path=='/signup'
                assert parse_qs(urlsplit(signin.get_attribute('href')).query)['convert']==['1']
                box=modal.bounding_box();assert box['x']>=0 and box['y']>=0 and box['x']+box['width']<=width+1 and box['y']+box['height']<=height+1
                assert modal.evaluate('(e)=>e.scrollWidth<=e.clientWidth && e.scrollHeight<=e.clientHeight'),(width,height)
                buttons=[primary.bounding_box(),signin.bounding_box(),dismiss.bounding_box()];assert buttons[0]['y']<buttons[1]['y']<buttons[2]['y']
                assert 'tt-action-secondary'not in primary.get_attribute('class')and 'tt-action-secondary'in signin.get_attribute('class')and 'tt-action'not in dismiss.get_attribute('class')
                page.screenshot(path=str(O/f'guest-prompt-{case}-{width}.png'))
                if case=='signup':
                    primary.click();expect(page.get_by_role('heading',name='Create your free account',exact=True)).to_be_visible();assert state['saved']and writes==['save']
                elif case=='signin':
                    signin.click();expect(page.get_by_role('heading',name='Sign in',exact=True)).to_be_visible();assert 'convert=1'in page.url and state['saved']and writes==['save']
                else:
                    dismiss.click();expect(modal).to_have_count(0);page.goto(origin+'/my-football?tab=interested')
                    page.get_by_role('button',name=__import__('re').compile(r'^INTERESTED \(1\)')).click();expect(page.get_by_text('Home 1',exact=True).first).to_be_visible();page.reload()
                    expect(page.get_by_role('button',name=__import__('re').compile(r'^INTERESTED \(1\)'))).to_be_visible();assert state['saved']and writes==['save']
            assert not errors,errors
            assert not any('google-analytics.com'in u or 'googletagmanager.com'in u for u in remote)
            results.append({'case':case,'viewport':[width,height],'passed':True,'production_requests':0});context.close()
        browser.close()
finally:server.shutdown()
(O/'browser-results.json').write_text(json.dumps(results,indent=2)+'\n',encoding='utf-8');print(json.dumps(results))
