"""Code-only tests of production-shaped static outputs, no remote access."""
import tempfile,subprocess,unittest,os,json,mimetypes
from pathlib import Path
ROOT=Path(__file__).parent
FRONT='https://singen3000.com'
BACK='https://singen3000.stirringjade16.chatgpt.site'
class HostedCandidate(unittest.TestCase):
 def test_candidate_exact_only_code_assets(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'practiceroom'
   subprocess.run(['node',str(ROOT/'build_practiceroom_candidate.mjs'),str(out),FRONT,BACK],check=True)
   self.assertEqual(len(list(out.rglob('*.html'))),6)
   page=(out/'library/index.html').read_text()
   self.assertIn('data-api-origin="'+BACK+'"',page);self.assertIn('data-frontend-origin="'+FRONT+'"',page)
   self.assertIn('id="login" hidden',page);self.assertNotIn('data-local-fixture',page);self.assertIn('connect-src '+BACK,page);self.assertIn('Choir password',page);self.assertIn('id="legacy-library" href="'+BACK+'/library"',page)
   for f in out.rglob('*'):
    if not f.is_file():continue
    self.assertIn(f.suffix,('.html','.mjs'))
    txt=f.read_text()
    self.assertNotIn('singen-access-v1',txt);self.assertNotIn('CHOIR_UNWRAP',txt);self.assertNotIn('Local technical fixture only',txt);self.assertNotRegex(txt,r'data:audio/mpeg;base64,[A-Za-z0-9+/=]{40,}')
   for f in ['index.html','harmony/index.html','rhythm/index.html','melody/index.html']:
    self.assertNotIn('Local preview · generic', (out/f).read_text())
   for slug in ['harmony','rhythm','melody']:
    page=(out/slug/'index.html').read_text();self.assertIn(BACK+'/'+slug,page);self.assertNotIn('sing-engine',page)
   script=(out/'library/protected_library.mjs').read_text()
   self.assertIn('location.origin!==setup.frontendOrigin',script);self.assertIn("location.protocol!=='https:'",script);self.assertIn("setup.localFixture==='1'",script)
 def test_public_generic_exercises_require_explicit_build_option(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'room';subprocess.run(['node',str(ROOT/'build_practiceroom_candidate.mjs'),str(out),FRONT,BACK,'--public-exercises'],check=True)
   self.assertNotIn('id="protected-exercise"',(out/'harmony/index.html').read_text())
   self.assertIn('id="legacy-library"',(out/'library/index.html').read_text())
 def test_invalid_destinations_never_build(self):
  with tempfile.TemporaryDirectory() as d:
   for i,(front,backend) in enumerate([(FRONT,FRONT),(FRONT,'http://127.0.0.1:8080'),('https://example.com',BACK),(FRONT,'https://backend.invalid'),(FRONT+'/',BACK),(FRONT,BACK+'/v1')]):
    out=Path(d)/str(i)
    p=subprocess.run(['node',str(ROOT/'build_protected_library.mjs'),str(out),backend,'--hosted',front],capture_output=True)
    self.assertNotEqual(p.returncode,0);self.assertFalse(out.exists())
 def test_local_fixture_retains_explicit_mode(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'fixture'
   subprocess.run(['node',str(ROOT/'build_protected_library.mjs'),str(out),'http://127.0.0.1:9988'],check=True)
   s=(out/'index.html').read_text();self.assertIn('data-local-fixture="1"',s);self.assertIn('Do not enter your real choir password',s)
 @unittest.skipUnless(os.environ.get('UEBEN_PAGES_BROWSER_TEST')=='1','Isolated actual Chromium CI only')
 def test_browser_host_lock_before_credentials(self):
  from playwright.sync_api import sync_playwright,expect
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'room';subprocess.run(['node',str(ROOT/'build_practiceroom_candidate.mjs'),str(out),FRONT,BACK],check=True)
   wrong='https://wrong-front.invalid'
   with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':390,'height':844});api=[]
    def route(r):
     from urllib.parse import urlsplit
     q=urlsplit(r.request.url)
     if q.netloc in ('singen3000.com','wrong-front.invalid') and q.path.startswith('/practiceroom/'):
      rel=q.path[len('/practiceroom/'):];f=out/(rel+'index.html' if rel.endswith('/') or not rel else rel)
      if f.is_file() and out in f.parents:r.fulfill(status=200,content_type='text/javascript' if f.suffix=='.mjs' else 'text/html',body=f.read_bytes());return
     if q.netloc==urlsplit(BACK).netloc:
      api.append((r.request.method,q.path,r.request.headers.get('origin'),r.request.post_data))
      headers={'Access-Control-Allow-Origin':FRONT,'Access-Control-Allow-Methods':'POST, GET','Access-Control-Allow-Headers':'Content-Type, Authorization, Accept','Cache-Control':'no-store'}
      if r.request.method=='OPTIONS':r.fulfill(status=204,headers=headers,body='');return
      if q.path=='/v1/session':
       import time
       assert json.loads(r.request.post_data)=={'password':'invented-browser-fixture-password'}
       r.fulfill(status=200,headers=headers,content_type='application/json',body=json.dumps({'listen':'a'*64,'upload':None,'expiresAt':int(time.time()*1000)+60000}));return
      if q.path=='/v1/catalogue':
       assert r.request.headers.get('authorization')=='Bearer '+'a'*64
       r.fulfill(status=200,headers=headers,content_type='application/json',body='{"pieces":[]}');return
     r.abort()
    page.route('**/*',route)
    try:
     page.goto(wrong+'/practiceroom/library/');expect(page.locator('#login')).to_be_hidden();expect(page.locator('#status')).to_contain_text('approved website address');assert api==[]
     page.goto(FRONT+'/practiceroom/library/');expect(page.locator('#login')).to_be_visible();page.locator('#password').fill('invented-browser-fixture-password');page.locator('#unlock').click();expect(page.locator('#members')).to_be_visible();expect(page.locator('#empty')).to_contain_text('No approved recordings');assert any(x[1]=='/v1/session' for x in api)
     assert page.evaluate('()=>[localStorage.length,sessionStorage.length]')==[0,0]
    finally:browser.close()
if __name__=='__main__':unittest.main()
