"""Focused real-browser fixture schedule layout regression; synthetic HTTP only.
Run after MATCHGOER_NATIVE_TARGET=synthetic node mobile-spike/build.mjs.
Python Playwright and the existing Edge installation are reused.
"""
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlsplit
from datetime import datetime,timezone
import argparse,json,re,threading
from playwright.sync_api import sync_playwright,expect
W=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();O=args.output;O.mkdir(parents=True,exist_ok=True);D=W/'mobile-spike/dist'
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*a,**k):super().__init__(*a,directory=str(D),**k)
 def do_GET(self):
  if not (D/self.path.split('?')[0].lstrip('/')).is_file():self.path='/index.html'
  super().do_GET()
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);origin='http://127.0.0.1:'+str(server.server_address[1]);threading.Thread(target=server.serve_forever,daemon=True).start()
fixture=dict(fixture_id=100,fixture_date='2026-10-31T15:00:00Z',venue_timezone='Europe/London',home_team='Stockport County',home_team_id=1,home_team_badge_url=None,away_team='AFC Wimbledon',away_team_id=2,away_team_badge_url=None,league_name='Synthetic local layout test',venue_id=1,venue_name='Edgeley Park',venue_city='Stockport',status='NS',home_goals=None,away_goals=None)
social=dict(fixture=fixture,terrace_rating=None,recommend_percentage=None,decision_reasons=[],highlight_eligible=False,ticket_action=None,ticket_guidance=None,official_channels=None,interested=False,open_to_meet=False,open_to_meet_count=0,profile=None,own_review=None,own_attendance=dict(attended=False,visit_id=None),board_closed=False,posts=[])
long_time='11:00 AM Australian Central Daylight Time (GMT+10:30) '+('LongTimezoneSegment'*4)
results=[]
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(channel='msedge',headless=True)
  for width,long in [(320,False),(375,False),(390,True),(430,True),(639,True),(640,True),(768,True),(1024,True)]:
   context=browser.new_context(viewport={'width':width,'height':844},is_mobile=True,has_touch=True,locale='en-US',timezone_id='America/New_York',user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148')
   context.add_init_script("window.CapacitorCustomPlatform={name:'ios'};window.Capacitor={PluginHeaders:[{name:'MatchgoerAuth',methods:[{name:'getPendingReturn',rtype:'promise'},{name:'addListener',rtype:'callback'},{name:'removeListener',rtype:'callback'}]}],nativePromise:async()=>({}),nativeCallback:()=> 'synthetic'};")
   if long:context.add_init_script("const OriginalDTF=Intl.DateTimeFormat;Intl.DateTimeFormat=new Proxy(OriginalDTF,{construct(target,args){const instance=Reflect.construct(target,args);if(args[1]?.timeZoneName)Object.defineProperty(instance,'format',{value:()=>"+json.dumps(long_time)+"});return instance;}});")
   page=context.new_page();page.clock.install(time=datetime(2026,11,10,17,tzinfo=timezone.utc));errors=[];remote=[];page.on('pageerror',lambda e:errors.append(str(e)))
   def route(r):
    u=urlsplit(r.request.url)
    if u.netloc==urlsplit(origin).netloc:return r.continue_()
    remote.append({'host':u.netloc,'path':u.path});headers={'Access-Control-Allow-Origin':origin,'Access-Control-Allow-Credentials':'true','Access-Control-Allow-Headers':'*','Access-Control-Allow-Methods':'*'}
    if r.request.method=='OPTIONS':return r.fulfill(status=204,headers=headers)
    data={}
    if u.path=='/session':data=dict(user_id=None,anonymous=True,audience_class='external',anonymous_activity=True)
    elif u.path.endswith('/social'):data=social
    elif u.path.endswith('/know'):data=None
    elif u.path=='/venue/1':data=dict(venue_id=1,name='Edgeley Park',city='Stockport',country='England',latitude=53.399,longitude=-2.165,capacity=None,address=None)
    elif u.path.endswith('/guide'):data=dict(venue_id=1,has_current_information=False,sections=[],before_match=[])
    elif u.path=='/terraces/photos':data=dict(photos=[],next_cursor=None)
    elif u.path.endswith('/tips') or u.path in ['/interested','/leagues']:data=[]
    r.fulfill(headers=headers,content_type='application/json',body=json.dumps(data))
   context.route('**/*',route);page.goto(origin+'/fixture/100');expect(page.get_by_text('Your timezone',exact=True)).to_be_visible()
   date=page.get_by_text('Date',exact=True).locator('..');zone=page.get_by_text('Your timezone',exact=True).locator('..');a=date.bounding_box();b=zone.bounding_box()
   expect(date.locator('dd')).to_have_text('Saturday, October 31, 2026');expect(zone.locator('dd')).to_have_text(long_time if long else '11:00 AM EDT')
   if width<640:assert b['y']>=a['y']+a['height']-1,('schedule overlap',width,a,b)
   else:assert abs(a['y']-b['y'])<1 and b['x']>=a['x']+a['width']-1,('expected columns',width,a,b)
   for dd in [date.locator('dd'),zone.locator('dd')]:assert dd.evaluate('(e)=>e.scrollWidth<=e.clientWidth'),('clipped schedule',width,dd.inner_text())
   assert date.locator('dd span').evaluate('(e)=>getComputedStyle(e).whiteSpace')=='normal'
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),('page overflow',width)
   assert not errors,errors
   if width in [375,390,768]:page.screenshot(path=str(O/f'fixture-schedule-{width}.png'),full_page=True)
   results.append({'width':width,'long_timezone':long,'layout':'stacked' if width<640 else 'two-column','passed':True,'all_nonlocal_requests_intercepted':True});(O/'responsive-browser-results.json').write_text(json.dumps(results,indent=2));context.close()
  browser.close()
finally:server.shutdown()
print(json.dumps({'passed':len(results),'results':results},indent=2))
