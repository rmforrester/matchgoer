"""Discover date/location and signup-copy regressions; all hosted HTTP is mocked."""
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs
from datetime import datetime,timezone
import argparse,json,threading
from playwright.sync_api import sync_playwright,expect

W=Path(__file__).resolve().parents[2];D=W/'mobile-spike/dist'
parser=argparse.ArgumentParser();parser.add_argument('--baseline',action='store_true');args=parser.parse_args()
O=W/'reports/ios-0.1.1-ux-maintenance-20261116';O.mkdir(exist_ok=True)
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
        cases=['map-date']if args.baseline else ['gps-date','custom-radius-date','map-date','manual-location','signup-reminder']
        for case in cases:
            context=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,timezone_id='America/New_York')
            context.add_init_script(init);page=context.new_page();page.set_default_timeout(10000);page.clock.install(time=datetime(2026,11,16,17,tzinfo=timezone.utc))
            searches=[];geocodes=[];writes=[];errors=[];remote=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc==urlsplit(origin).netloc:return r.continue_()
                remote.append(u.netloc+u.path)
                headers={'Access-Control-Allow-Origin':origin,'Access-Control-Allow-Credentials':'true','Access-Control-Allow-Headers':'*','Access-Control-Allow-Methods':'*'}
                if r.request.method=='OPTIONS':return r.fulfill(status=204,headers=headers)
                data={}
                if 'tile' in u.netloc:return r.fulfill(status=200,content_type='image/png',body=__import__('base64').b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg=='))
                if u.path=='/nearby':
                    q={k:v[0]for k,v in parse_qs(u.query).items()};searches.append(q)
                    data=[dict(fixture_id=i,fixture_date=date,home_team=f'Home {i}',away_team=f'Away {i}',league_name='Synthetic League',league_id=1,venue_id=101,venue_name='Test Ground',venue_city='Test City',latitude=51.5,longitude=-.12,distance_miles=1,review_count=0,open_to_meet_count=0,home_goals=None,away_goals=None,away_day_score=None,atmosphere_score=None,recommend_percentage=None,lead_decision_reason=None,decision_reasons=[],highlight_eligible=False,status='NS',venue_timezone='Europe/London')for i,date in [(1,'2026-11-21T15:00:00Z'),(2,'2026-11-28T15:00:00Z')]]
                    headers.update({'x-total-matches':'2','Access-Control-Expose-Headers':'x-total-matches'})
                elif u.path=='/session':data={'anonymous':True,'anonymous_activity':False,'user_id':None,'audience_class':'unclassified'}
                elif u.path in ['/leagues','/interested','/my-grounds','/visited-venues','/visited-venue-ids'] or u.path.endswith('/tips'):data=[]
                elif u.path=='/terraces/photos':data={'photos':[],'next_cursor':None}
                elif u.path=='/account/conversion-handoff':
                    writes.append('mock-handoff');data={'handoff_token':'synthetic-handoff-'+'x'*32,'expires_at':'2026-11-17T17:00:00Z'}
                elif u.path.endswith('/auth/v1/signup'):
                    writes.append('mock-signup');data={'user':{'id':'11111111-1111-4111-8111-111111111111','email':'qa@example.test','identities':[{'provider':'email'}]},'session':None}
                elif 'geoapify' in u.netloc:
                    geocodes.append('autocomplete');data={'results':[{'place_id':'paris-test','city':'Paris','country':'France','lat':48.8566,'lon':2.3522}]}
                elif 'nominatim' in u.netloc:
                    geocodes.append('manual');data=[{'lat':'45.75','lon':'4.85','display_name':'Lyon, France'}]
                return r.fulfill(headers=headers,content_type='application/json',body=json.dumps(data))
            context.route('**/*',route)
            if case=='signup-reminder':
                page.goto(origin+'/signup');page.get_by_label('Email',exact=True).fill('qa@example.test');page.locator('input[type=password]').fill('Synthetic-password-123')
                page.get_by_role('button',name='Create free account',exact=True).click()
                expect(page.get_by_role('heading',name='Check your email',exact=True)).to_be_visible()
                text=page.get_by_text(reminder,exact=True);expect(text).to_be_visible()
                assert text.evaluate('(e)=>e.scrollWidth<=e.clientWidth')
                assert writes==['mock-handoff','mock-signup'],writes
                page.screenshot(path=str(O/'signup-confirmation-390.png'),full_page=True)
            else:
                page.goto(origin+'/');page.get_by_role('button',name='Find football near me this weekend',exact=True).click()
                page.wait_for_function("localStorage.getItem('matchgoer.discover-search.v1')?.includes('Current location')")
                page.wait_for_timeout(150)
                assert not errors,errors
                assert searches and page.evaluate('window.__geoCalls')==1
                if case=='custom-radius-date':
                    page.get_by_role('button',name='Change search',exact=True).click()
                    page.locator('form details > summary').first.click();page.locator('form select').select_option('50')
                    page.get_by_role('button',name='Search',exact=True).click()
                    page.wait_for_function("JSON.parse(localStorage.getItem('matchgoer.discover-search.v1')||'{}').appliedSearch?.radius===50")
                if case=='map-date':
                    target=page.locator('.leaflet-container');target.scroll_into_view_if_needed();box=target.bounding_box()
                    page.mouse.move(box['x']+box['width']*.7,box['y']+box['height']*.5);page.mouse.down();page.mouse.move(box['x']+box['width']*.2,box['y']+box['height']*.5,steps=12);page.mouse.up()
                    page.get_by_role('button',name='Search this area',exact=True).click()
                    try:page.wait_for_function("JSON.parse(localStorage.getItem('matchgoer.discover-search.v1')||'{}').appliedSearch?.mode==='viewport'",timeout=10000)
                    except Exception:
                        (O/'browser-debug.json').write_text(json.dumps({'errors':errors,'searches':searches,'saved':page.evaluate("localStorage.getItem('matchgoer.discover-search.v1')"),'text':page.locator('main').inner_text()[:2000]},indent=2));raise
                page.get_by_role('button',name='Change search',exact=True).click()
                if case=='manual-location':
                    where=page.get_by_role('combobox',name='Where',exact=True);where.fill('Paris');page.get_by_role('listbox',name='Location suggestions').get_by_role('option').first.click()
                    page.wait_for_function("JSON.parse(localStorage.getItem('matchgoer.discover-search.v1')||'{}').locationQuery?.startsWith('Paris')")
                    assert abs(float(searches[-1]['latitude'])-48.8566)<.01,searches[-1]
                    page.get_by_role('button',name='Change search',exact=True).click();where.fill('Lyon');page.get_by_role('button',name='Search',exact=True).click()
                    page.wait_for_function("JSON.parse(localStorage.getItem('matchgoer.discover-search.v1')||'{}').locationQuery==='Lyon, France'")
                    assert abs(float(searches[-1]['latitude'])-45.75)<.01
                    page.get_by_role('button',name='Change search',exact=True).click();page.get_by_role('button',name='Clear location',exact=True).click();count=len(searches)
                    page.get_by_role('button',name='Search',exact=True).click();expect(page.get_by_text('Enter a city or location to search.',exact=True)).to_be_visible();assert len(searches)==count
                else:
                    previous=searches[-1].copy();saved=page.evaluate("JSON.parse(localStorage.getItem('matchgoer.discover-search.v1'))")
                    page.locator('form button[aria-haspopup="dialog"]').click()
                    page.get_by_role('dialog',name='Choose match dates').get_by_role('button',name='Next weekend',exact=True).click()
                    count=len(searches);page.get_by_role('button',name='Search',exact=True).click()
                    if args.baseline:
                        expect(page.get_by_text('Enter a city or location to search.',exact=True)).to_be_visible();assert len(searches)==count
                        results.append({'case':case,'baseline_regression_reproduced':True,'valid_coordinates_retained_but_city_required':True});context.close();continue
                    expect(page.get_by_text('Enter a city or location to search.',exact=True)).to_have_count(0)
                    page.wait_for_function("JSON.parse(localStorage.getItem('matchgoer.discover-search.v1')||'{}').appliedSearch?.startDate==='2026-11-27'")
                    now=page.evaluate("JSON.parse(localStorage.getItem('matchgoer.discover-search.v1'))")
                    assert now['draftCoordinates']==saved['draftCoordinates'] and now['radius']==saved['radius']
                    assert now['appliedSearch']['mode']==saved['appliedSearch']['mode']
                    for key in ['latitude','longitude','north','south','east','west']:assert searches[-1][key]==previous[key],(key,searches[-1],previous)
                    assert searches[-1]['start_date']!=previous['start_date'] and searches[-1]['end_date']!=previous['end_date']
                    assert not geocodes and page.evaluate('window.__geoCalls')==1
                    expect(page.get_by_text('Home 2',exact=True).first).to_be_visible()
                    assert page.locator('.leaflet-marker-icon').count()>0
            assert not errors,errors
            assert not any('google-analytics.com' in u or 'googletagmanager.com' in u for u in remote)
            results.append({'case':case,'passed':True,'hosted_requests_mocked':True});context.close()
        browser.close()
finally:server.shutdown()
(O/('baseline-browser-results.json'if args.baseline else'browser-results.json')).write_text(json.dumps(results,indent=2)+'\n',encoding='utf-8')
print(json.dumps(results))
