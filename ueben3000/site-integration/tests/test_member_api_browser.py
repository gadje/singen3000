"""Actual browser cross-origin approved synthetic protected MP3 and exact hash."""
import json,os,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).parent
@unittest.skipUnless(os.environ.get('UEBEN_PAGES_BROWSER_TEST')=='1','Browser acceptance runs in isolated Chromium CI')
class RealMemberApiBrowser(unittest.TestCase):
 def test_actual_protected_media(self):
  from playwright.sync_api import sync_playwright,expect
  proc=subprocess.Popen(['node',str(ROOT/'member-api-browser-fixture.mjs')],stdout=subprocess.PIPE,text=True)
  try:
   line=proc.stdout.readline()
   while line and not line.startswith('MEMBER_FIXTURE_READY:'):line=proc.stdout.readline()
   if not line:raise RuntimeError('Synthetic protected fixture did not start')
   config=json.loads(line.split(':',1)[1]);front,back=config['front'],config['back'];url=front+'/singen3000/practiceroom/library/'
   with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('UEBEN_CHROMIUM'),args=['--no-sandbox','--autoplay-policy=no-user-gesture-required']);page=browser.new_page(viewport={'width':390,'height':844});requests=[];page.on('request',lambda r:requests.append(r.url));page.goto(url)
    page.locator('#password').fill('bad-fixture-password');page.get_by_role('button',name='Unlock').click();expect(page.locator('#status')).to_have_text('Denied');expect(page.locator('#catalogue')).to_have_text('')
    page.locator('#password').fill('synthetic-member-only');page.get_by_role('button',name='Unlock').click();expect(page.locator('#status')).to_have_text('Unlocked');expect(page.locator('#catalogue')).to_contain_text('Original synthetic tone');expect(page.locator('#password')).to_have_value('')
    page.locator('#decode').click();expect(page.locator('#status')).to_contain_text(config['stemHash'],timeout=15000);text=page.locator('#status').text_content();self.assertTrue(text.startswith('Decoded '));self.assertLess(abs(float(text.split()[1][:-1])-1),.15)
    page.locator('#blocked').click();expect(page.locator('#status')).to_have_text('Unapproved denied');page.locator('#upload').click();expect(page.locator('#status')).to_have_text('Upload denied');page.locator('#lock').click();expect(page.locator('#status')).to_have_text('Locked');expect(page.locator('#catalogue')).to_have_text('')
    page.locator('#password').fill('synthetic-upload-only');page.get_by_role('button',name='Unlock').click();expect(page.locator('#status')).to_have_text('Unlocked');page.locator('#upload').click();expect(page.locator('#status')).to_have_text('Synthetic score queued');page.locator('#lock').click();expect(page.locator('#status')).to_have_text('Locked')
    self.assertEqual(page.evaluate('()=>[localStorage.length,sessionStorage.length]'),[0,0]);self.assertEqual(page.context.cookies(),[]);self.assertTrue(any(x.startswith(back+'/v1/piece?id=') for x in requests));self.assertFalse(any('synthetic-member-only' in x for x in requests));self.assertTrue(all(x.startswith((front+'/',back+'/')) for x in requests));browser.close()
  finally:proc.terminate();proc.wait(timeout=20);proc.stdout.close()
if __name__=='__main__':unittest.main()
