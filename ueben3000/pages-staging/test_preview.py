"""Local browser test of generic original exercise code under a Pages subpath."""
import contextlib,functools,http.server,os,shutil,subprocess,tempfile,threading,unittest
from pathlib import Path
ROOT=Path(__file__).parent
class Pages(unittest.TestCase):
 def test_static_build_no_private_data(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'pages';subprocess.run(['node',str(ROOT/'build_preview.mjs'),str(out)],check=True)
   self.assertEqual(len(list(out.rglob('*.html'))),5)
   for f in out.rglob('*.html'):
    html=f.read_text();self.assertNotIn('LOGO_DATA',html);self.assertNotIn('/unlock',html);self.assertNotIn('singen-access-v1',html);self.assertIn("connect-src 'none'",html)
   self.assertNotIn('type="password"',(out/'library/index.html').read_text())
 @unittest.skipUnless(os.environ.get('UEBEN_PAGES_BROWSER_TEST')=='1','Browser acceptance runs in isolated Chromium CI')
 def test_generic_subpath_preview(self):
  self._verify_practice_path('singen3000/practiceroom')
 @unittest.skipUnless(os.environ.get('UEBEN_PAGES_BROWSER_TEST')=='1','Browser acceptance runs in isolated Chromium CI')
 def test_custom_domain_preview(self):
  self._verify_practice_path('practiceroom')
 def _verify_practice_path(self,relative_path):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);site=root/relative_path;site.parent.mkdir(exist_ok=True)
   subprocess.run(['node',str(ROOT/'build_preview.mjs'),str(site)],check=True)
   self.assertEqual(len(list(site.rglob('*.html'))),5)
   handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=d);server=http.server.ThreadingHTTPServer(('127.0.0.1',0),handler);t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
   base=f'http://127.0.0.1:{server.server_port}/{relative_path}/'
   try:
    from playwright.sync_api import sync_playwright,expect
    with sync_playwright() as pw:
     browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('UEBEN_CHROMIUM'),args=['--no-sandbox','--autoplay-policy=no-user-gesture-required']);page=browser.new_page(viewport={'width':390,'height':844});errors=[];external=[]
     page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:external.append(r.url) if not r.url.startswith(base) and not r.url.startswith('data:') else None)
     page.goto(base);expect(page.locator('h1')).to_have_text('Üben3000');expect(page.get_by_text('Local preview',exact=True)).to_be_visible()
     for sub,title in [('library','Music Library'),('harmony','Harmony'),('rhythm','Rhythm'),('melody','Melody')]:
      page.locator(f'a[href="./{sub}/"]').click();expect(page.locator('h1')).to_have_text(title);self.assertEqual(page.url,base+sub+'/')
      if sub=='library':expect(page.get_by_text('The private library, login and upload backend are not connected',exact=False)).to_be_visible();self.assertEqual(page.locator('input[type=password]').count(),0)
      elif sub=='harmony':page.locator('#listen').click();page.wait_for_timeout(200);expect(page.locator('#notation')).to_be_visible()
      elif sub=='rhythm':page.locator('#mic').uncheck();page.locator('#next').click();expect(page.locator('#score svg')).to_be_visible()
      else:page.locator('#mic').uncheck();page.locator('#mode').select_option('read');expect(page.locator('#startCue')).to_be_visible();page.locator('#next').click();expect(page.locator('#score svg')).to_be_visible()
      page.locator('a[href="../"]').click();self.assertEqual(page.url,base)
     self.assertEqual(errors,[]);self.assertEqual(external,[]);browser.close()
   finally:server.shutdown();server.server_close();t.join()
if __name__=='__main__':unittest.main()
