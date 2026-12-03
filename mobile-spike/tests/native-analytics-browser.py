"""Actual native bundle + mocked Capacitor bridge; ALL nonlocal HTTP intercepted."""
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlsplit
import json,threading
from playwright.sync_api import sync_playwright,expect

W=Path(__file__).resolve().parents[2];D=W/"mobile-spike/dist";O=W/"reports/ios-0.1.1-native-analytics-20261116"
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw):super().__init__(*a,directory=str(D),**kw)
    def do_GET(self):
        if not (D/self.path.split('?')[0].lstrip('/')).is_file():self.path='/index.html'
        super().do_GET()
    def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);origin='http://127.0.0.1:'+str(server.server_address[1]);threading.Thread(target=server.serve_forever,daemon=True).start()
fixture=dict(fixture_id=100,fixture_date='2026-12-01T15:00:00Z',venue_timezone='Europe/London',home_team='Synthetic Home',home_team_id=1,away_team='Synthetic Away',away_team_id=2,league_name='Local analytics test',venue_id=1,venue_name='Synthetic Ground',venue_city='Test',status='NS')
social=dict(fixture=fixture,terrace_rating=None,recommend_percentage=None,decision_reasons=[],highlight_eligible=False,ticket_action=None,ticket_guidance=None,official_channels=None,interested=False,open_to_meet=False,open_to_meet_count=0,profile=None,own_review=None,own_attendance=dict(attended=False,visit_id=None),board_closed=False,posts=[])
init="""window.CapacitorCustomPlatform={name:'ios'};window.__analyticsStates=[];window.__analyticsEvents=[];window.__analyticsEnabled=false;window.__analyticsFailure=false;
window.Capacitor={PluginHeaders:[{name:'MatchgoerAuth',methods:[{name:'getPendingReturn',rtype:'promise'},{name:'addListener',rtype:'callback'},{name:'removeListener',rtype:'callback'}]},{name:'MatchgoerAnalytics',methods:[{name:'setState',rtype:'promise'},{name:'logEvent',rtype:'promise'}]}],
nativeCallback:()=> 'synthetic', nativePromise:async(plugin,method,options)=>{if(plugin!=='MatchgoerAnalytics')return {};if(window.__analyticsFailure)throw new Error('Synthetic unavailable bridge');if(method==='setState'){window.__analyticsStates.push(options);window.__analyticsEnabled=options.consent==='accepted'&&options.audience!==null&&options.pageAllowed;return {enabled:window.__analyticsEnabled};}if(method==='logEvent'){if(window.__analyticsEnabled)window.__analyticsEvents.push(options);return {recorded:window.__analyticsEnabled};}return {};}};"""
results=[]
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='msedge',headless=True)
        for mode in ['fresh-accept-withdraw','persisted-accepted','transport-failure']:
            context=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
            context.add_init_script(init)
            if mode=='persisted-accepted':context.add_init_script("localStorage.setItem('matchgoer.analytics-consent.v1','accepted')")
            if mode=='transport-failure':context.add_init_script("window.__analyticsFailure=true")
            remote=[];errors=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc==urlsplit(origin).netloc:return r.continue_()
                remote.append(u.netloc+u.path)
                headers={'Access-Control-Allow-Origin':origin,'Access-Control-Allow-Credentials':'true','Access-Control-Allow-Headers':'*','Access-Control-Allow-Methods':'*'}
                if r.request.method=='OPTIONS':return r.fulfill(status=204,headers=headers)
                data={}
                if u.path.endswith('/social'):data=social
                elif u.path.endswith('/know'):data=None
                elif u.path.endswith('/guide'):data=dict(venue_id=1,has_current_information=False,sections=[],before_match=[])
                elif u.path=='/venue/1':data=dict(venue_id=1,name='Synthetic Ground',city='Test',country='England',latitude=None,longitude=None)
                elif u.path=='/terraces/photos':data=dict(photos=[],next_cursor=None)
                elif u.path.endswith('/tips') or u.path in ['/interested','/leagues']:data=[]
                r.fulfill(headers=headers,content_type='application/json',body=json.dumps(data))
            context.route('**/*',route);page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(origin+'/fixture/100')
            expect(page.get_by_text('Synthetic Home',exact=False).first).to_be_visible()
            if mode!='persisted-accepted':
                expect(page.get_by_role('button',name='Accept analytics',exact=True)).to_be_visible()
                assert page.evaluate('window.__analyticsEvents.length')==0
                page.get_by_role('button',name='Accept analytics',exact=True).click()
            if mode=='transport-failure':
                page.wait_for_timeout(100);assert page.evaluate('window.__analyticsEvents.length')==0
                page.evaluate("window.__analyticsFailure=false;document.dispatchEvent(new Event('visibilitychange'))")
            page.wait_for_function("window.__analyticsEvents.some(e=>e.name==='fixture_view')")
            events=page.evaluate('window.__analyticsEvents');states=page.evaluate('window.__analyticsStates')
            assert sum(e['name']=='page_view' for e in events)==1,events
            assert sum(e['name']=='fixture_view' for e in events)==1,events
            assert states[-1]['audience']=='unclassified'
            page.evaluate("window.dispatchEvent(new Event('matchgoer-analytics-ready'))")
            page.wait_for_timeout(50)
            assert page.evaluate("window.__analyticsEvents.filter(e=>e.name==='fixture_view').length")==1
            if mode=='fresh-accept-withdraw':
                page.get_by_role('button',name='Withdraw analytics consent',exact=True).click()
                page.wait_for_function("window.__analyticsStates.at(-1)?.consent==='rejected'")
                assert page.evaluate('window.__analyticsEnabled') is False
                page.reload();expect(page.get_by_role('button',name='Analytics preferences',exact=True)).to_be_visible()
                assert page.evaluate('window.__analyticsEvents.length')==0
            assert not errors,errors
            assert not any('google-analytics.com' in x or 'googletagmanager.com' in x or 'firebase' in x for x in remote),remote
            results.append({'case':mode,'passed':True,'all_remote_requests_mocked':True,'google_collection_requests':0})
            context.close()
        browser.close()
finally:server.shutdown()
(O/'native-browser-results.json').write_text(json.dumps(results,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'browser_journeys_passed':len(results),'production_events_sent':0}))
