"""Regression through the existing real member gate and reusable player.

The isolated test server generates a fresh password and encrypted generic UI.
Only original technical test score/audio enter browser. No real choir secrets.
"""
from pipeline import require
import time

def probe_member(site,source,password,voices,*,chromium=None):
    from playwright.sync_api import sync_playwright,expect
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,executable_path=chromium,args=['--no-sandbox','--autoplay-policy=no-user-gesture-required'])
        page=browser.new_page(viewport={'width':390,'height':844})
        errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
        def wait(expr,seconds=12,arg=None):
            deadline=time.monotonic()+seconds
            while time.monotonic()<deadline:
                if page.evaluate(expr,arg):return
                time.sleep(.05)
            raise RuntimeError('Member playback state did not advance: '+expr)
        try:
            page.goto(site+'/member?id='+source,wait_until='domcontentloaded')
            field=page.locator('#choir-password');expect(field).to_be_visible()
            require(page.locator('#sheet').count()==0,'Score shown before unlock')
            field.fill('incorrect');page.locator('#password-visibility').click()
            expect(field).to_have_attribute('type','text');expect(field).to_have_value('incorrect')
            page.locator('#password-visibility').click();expect(field).to_have_attribute('type','password')
            page.locator('#unlock-button').click();expect(page.locator('#unlock-button')).to_be_enabled()
            require(page.locator('#sheet').count()==0,'Incorrect password unlocked asset')
            field.fill(password);page.locator('#unlock-button').click()
            expect(page.locator('#sheet')).to_be_visible(timeout=15000)
            require(page.locator('.channel').count()==voices,'Member mixer omitted voices')
            require(page.evaluate('()=>tracks.every(t=>t.instrument.value==="Rhodes")'),'Default sound changed')
            require(page.locator('#phonePlay').is_visible(),'Mobile playback control missing')
            require(page.evaluate('()=>typeof beatTimes==="undefined"||!beatTimes||JSON.stringify(explicitBeats(0))===JSON.stringify(beatTimes.filter(t=>t<secs[1]))'),'Member exact performed beat grid missing')
            page.locator('#sound').select_option('Robot Choir')
            page.locator('#phonePlay').click();wait('()=>running&&now()>.08')
            require(page.evaluate('()=>rawRobot.filter(Boolean).length===tracks.length&&rendered.every(r=>r.speed===1)'),'Not all MP3 stems decoded')
            page.locator('#phonePlay').click();wait('()=>!running&&!starting')
            target=page.evaluate('Math.min(.5,end/3)')
            page.locator('#seek').evaluate('(el,v)=>{el.value=String(v);el.dispatchEvent(new Event("input",{bubbles:true}));}',target)
            require(abs(page.evaluate('now()')-target)<.02,'Member seek did not apply')
            page.locator('#phoneMixer').click()
            page.locator('.channel').first.locator('input').evaluate('el=>{el.value="0";el.dispatchEvent(new Event("input",{bubbles:true}));}')
            require(page.evaluate('()=>Number(tracks[0].f.value)===0'),'Member mix did not apply')
            page.locator('#speed').fill(str(round(page.evaluate('Number($("speed").value)')*1.2)))
            page.locator('#speed').dispatch_event('change')
            require(page.evaluate('rate>1'),'Member tempo did not apply')
            page.locator('#to').fill('1');page.locator('#to').dispatch_event('change')
            page.locator('#loop').click();require(page.evaluate('()=>repeat&&first===1&&lastBar===1&&pos===0'),'Member loop bounds incorrect')
            page.locator('#metronome').check()
            page.locator('#phonePlay').click();wait('()=>running&&now()>.04')
            require(page.evaluate('()=>rendered.every(r=>r.speed===rate&&Math.abs(r.buffer.duration-end/rate)<.1)'),'Pitch-preserving stretch output length differs')
            before=page.evaluate('stamp');wait('old=>stamp>old',seconds=15,arg=before)
            require(page.evaluate('()=>running&&now()<hi()'),'Member loop did not wrap')
            page.locator('#phonePlay').click();wait('()=>!running')
            require(not errors,'Uncaught member UI errors: '+','.join(errors))
        finally:browser.close()
