"""Actual generic rehearsal UI using only the original synthetic technical tone."""
import json,os,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).parent
@unittest.skipUnless(os.environ.get('UEBEN_PAGES_BROWSER_TEST')=='1','Browser acceptance runs in isolated Chromium CI')
class FullMemberPlayer(unittest.TestCase):
 def test_generic_player_lock_expiry_and_upload(self):
  from playwright.sync_api import sync_playwright,expect
  env={**os.environ,'MEMBER_FIXTURE_TTL_MS':'30000'}
  proc=subprocess.Popen(['node',str(ROOT/'member-api-browser-fixture.mjs')],stdout=subprocess.PIPE,text=True,env=env)
  try:
   line=proc.stdout.readline()
   while line and not line.startswith('MEMBER_FIXTURE_READY:'):line=proc.stdout.readline()
   if not line:raise RuntimeError('Synthetic protected fixture did not start')
   config=json.loads(line.split(':',1)[1]);front,back=config['front'],config['back'];url=front+'/singen3000/practiceroom/library-full/'
   with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('UEBEN_CHROMIUM'),args=['--no-sandbox','--autoplay-policy=no-user-gesture-required']);page=browser.new_page(viewport={'width':390,'height':844});requests=[];errors=[];page.on('request',lambda r:requests.append(r.url));page.on('pageerror',lambda e:errors.append(str(e)));page.goto(url)
    page.locator('#password').fill('bad-fixture-password');page.locator('#show').click();expect(page.locator('#password')).to_have_attribute('type','text');page.get_by_role('button',name='Unlock').click();expect(page.locator('#status')).to_contain_text('Unable to unlock');expect(page.locator('#password')).to_have_attribute('type','password')
    page.locator('#password').fill('synthetic-member-only');page.get_by_role('button',name='Unlock').click();expect(page.locator('#list')).to_contain_text('Original synthetic tone');expect(page.locator('#password')).to_have_value('');expect(page.locator('#uploads')).to_be_hidden()
    page.locator('#search').fill('not found');expect(page.locator('#empty')).to_contain_text('No matching');page.locator('#search').fill('synthetic');page.locator('.piece').click()
    frame=page.frame_locator('iframe');expect(frame.locator('h1')).to_have_text('Original synthetic tone');expect(frame.locator('#sheet')).to_be_visible();expect(frame.locator('#save')).to_have_count(0);expect(frame.locator('#saveMobile')).to_have_count(0)
    # Actual legacy rehearsal engine, not a bespoke test-only audio button.
    frame.locator('#sound').select_option('Robot Choir');frame.locator('#metronome').check();frame.locator('#loop').click();frame.locator('#phonePlay').click(timeout=5000)
    expect(frame.locator('#phonePlay')).to_have_text('Pause',timeout=8000);page.frames[-1].wait_for_function("()=>rawRobot.length===1 && rawRobot[0]?.duration>0.85 && running && ctx.state==='running'",timeout=8000)
    frame.locator('#phonePlay').click(timeout=5000);expect(frame.locator('#phonePlay')).to_have_text('Play')
    page.locator('#back').click();expect(page.locator('iframe')).to_have_count(0);page.locator('.piece').click();expect(page.frame_locator('iframe').locator('h1')).to_have_text('Original synthetic tone')
    frame=page.frame_locator('iframe');frame.locator('#sound').select_option('Robot Choir');frame.locator('#loop').click();frame.locator('#phonePlay').click(timeout=5000);page.frames[-1].wait_for_function("()=>running",timeout=8000)
    # Expiration removes a currently playing frame; the TTL is real.
    expect(page.locator('#status')).to_contain_text('session expired',timeout=35000);expect(page.locator('iframe')).to_have_count(0);expect(page.locator('#list')).to_be_empty();expect(page.locator('#login')).to_be_visible()
    page.locator('#password').fill('synthetic-upload-only');page.get_by_role('button',name='Unlock').click();expect(page.locator('#uploads')).to_be_visible()
    page.locator('#pdf').set_input_files({'name':'original-ui-fixture.pdf','mimeType':'application/pdf','buffer':b'%PDF-1.0\nTechnical UI fixture, not music\n%%EOF'});page.locator('#upload').click();expect(page.locator('#queue-status')).to_contain_text('Score received')
    page.locator('.piece').click();expect(page.frame_locator('iframe').locator('h1')).to_have_text('Original synthetic tone');page.locator('#player-logout').click();expect(page.locator('iframe')).to_have_count(0);expect(page.locator('#login')).to_be_visible();expect(page.locator('#uploads')).to_be_hidden();expect(page.locator('#queue-status')).to_be_empty()
    self.assertEqual(page.evaluate('()=>[localStorage.length,sessionStorage.length]'),[0,0]);self.assertEqual(page.context.cookies(),[])
    self.assertTrue(any(x.startswith(back+'/v1/piece?id=') for x in requests));self.assertFalse(any('synthetic-member-only' in x or 'synthetic-upload-only' in x for x in requests));self.assertTrue(all(x.startswith((front+'/',back+'/','data:','blob:')) for x in requests));self.assertEqual(errors,[]);browser.close()
  finally:proc.terminate();proc.wait(timeout=20);proc.stdout.close()
if __name__=='__main__':unittest.main()
