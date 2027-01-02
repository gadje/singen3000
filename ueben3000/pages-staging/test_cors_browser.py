"""Actual browser against two local synthetic HTTP origins; no credentials."""
import json,os,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).parent
@unittest.skipUnless(os.environ.get('UEBEN_PAGES_BROWSER_TEST')=='1','Browser acceptance runs in isolated Chromium CI')
class CorsBrowser(unittest.TestCase):
 def test_role_cors_and_logout(self):
  from playwright.sync_api import sync_playwright,expect
  proc=subprocess.Popen(['node',str(ROOT/'browser_cors_fixture.mjs')],stdout=subprocess.PIPE,text=True)
  try:
   config=json.loads(proc.stdout.readline());front,back=config['front'],config['back'];url=front+'/singen3000/practiceroom/library/'
   with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('UEBEN_CHROMIUM'),args=['--no-sandbox']);page=browser.new_page(viewport={'width':390,'height':844});requests=[];page.on('request',lambda r:requests.append(r.url));page.on('console',lambda m:print('Synthetic browser:',m.type,m.text) if m.type in ('warning','error') else None);page.on('response',lambda r:print('Synthetic response:',r.status,r.url.split('?')[0]) if r.url.startswith(back+'/') else None);page.on('requestfailed',lambda r:print('Synthetic request failed:',r.url.split('?')[0],r.failure) if r.url.startswith(back+'/') else None);page.goto(url)
    page.locator('#password').fill('incorrect-placeholder');page.get_by_role('button',name='Unlock').click();expect(page.locator('#status')).to_have_text('Denied');expect(page.locator('#catalogue')).to_have_text('')
    page.locator('#password').fill('fixture-member');page.locator('#show').click();expect(page.locator('#password')).to_have_attribute('type','text');page.get_by_role('button',name='Unlock').click();expect(page.locator('#status')).to_have_text('Unlocked');expect(page.locator('#catalogue')).to_contain_text('Original fixture');expect(page.locator('#password')).to_have_attribute('type','password');expect(page.locator('#password')).to_have_value('')
    page.locator('#upload').click();expect(page.locator('#status')).to_have_text('Upload denied');page.locator('#lock').click();expect(page.locator('#status')).to_have_text('Locked');expect(page.locator('#catalogue')).to_have_text('')
    page.locator('#password').fill('fixture-admin');page.get_by_role('button',name='Unlock').click();expect(page.locator('#status')).to_have_text('Unlocked');page.locator('#upload').click();expect(page.locator('#status')).to_have_text('Upload allowed');page.locator('#lock').click();expect(page.locator('#status')).to_have_text('Locked')
    self.assertEqual(page.evaluate('()=>[localStorage.length,sessionStorage.length]'),[0,0]);self.assertEqual(page.context.cookies(),[])
    self.assertTrue(any(x.startswith(back+'/v1/session') for x in requests));self.assertTrue(all(x.startswith((front+'/',back+'/')) for x in requests));self.assertFalse(any('fixture-member' in x or 'fixture-admin' in x for x in requests))
    # Different frontend hostname on the same local port: both CSP and backend
    # CORS guard refuse private requests; frontend mount cannot mint a token.
    page.goto(url.replace('127.0.0.1','localhost'));page.locator('#password').fill('fixture-member');page.get_by_role('button',name='Unlock').click();expect(page.locator('#status')).to_have_text('Denied');expect(page.locator('#catalogue')).to_have_text('')
    browser.close()
  finally:proc.terminate();proc.wait(timeout=10);proc.stdout.close()
if __name__=='__main__':unittest.main()
