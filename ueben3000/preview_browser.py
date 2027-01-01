"""Automated browser acceptance for our own isolated candidate UI.

The test opens the exact authenticated preview, decodes all actual MP3s,
exercises controls and validates playback state. No captured content or
credentials printed. Playwright is a test dependency, not a browsing agent.
"""
from pathlib import Path
import time
from pipeline import require

def probe(client,receipt,package,*,chromium=None):
    from playwright.sync_api import sync_playwright,expect
    source=receipt['source_sha256'];candidate=receipt['payload_sha256']
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,executable_path=chromium,args=['--no-sandbox','--autoplay-policy=no-user-gesture-required'])
        # Owner-private hosted staging dispatch is scoped to this origin.
        # Test route intercept adds header only to exact origin; no credentials
        # on cross-origin navigation or redirects.
        page=browser.new_page(viewport={'width':390,'height':844})
        def wait(expr,seconds=5,arg=None):
            deadline=time.monotonic()+seconds
            while time.monotonic()<deadline:
                if page.evaluate(expr,arg):return
                time.sleep(.05)
            raise RuntimeError('Playback state did not advance')
        errors=[];page.on('pageerror',lambda e: errors.append(type(e).__name__))
        if client.platform_token:
            def route(r):
                if r.request.url.startswith(client.site+'/'):
                    r.continue_(headers={**r.request.headers,'OAI-Sites-Authorization':'Bearer '+client.platform_token})
                else:r.abort()
            page.route('**/*',route)
        try:
            page.goto(client.site+'/preview',wait_until='domcontentloaded',timeout=30000)
            require(page.locator('#player').is_hidden(),'Preview not initially locked')
            page.locator('#source').fill(source);page.locator('#candidate').fill(candidate);page.locator('#ticket').fill(client.ticket(source,candidate));page.locator('#load').click()
            expect(page.locator('#status')).to_have_text('Ready',timeout=20000)
            require(page.locator('#mixer input').count()==len(receipt['audio']),'Missing decoded parts')
            require(page.evaluate("buffers.length===manifest.audio.length&&buffers.every(b=>b.duration>0)"),'Audio decode incomplete')
            require(page.locator('#score img').count()>0,'Missing score')
            require(page.evaluate('()=>!manifest.metadata.beatTimes||JSON.stringify(clickTimes)===JSON.stringify(manifest.metadata.beatTimes)'),'Exact performed metronome grid missing')
            page.locator('#play').click();wait('()=>playing&&current()>.1')
            require(page.evaluate("sources.length===buffers.length&&gains.length===buffers.length&&sources.every(s=>s.playbackRate.value===1)"),'Shared playback nodes missing')
            page.locator('#play').click();require(page.evaluate('!playing&&sources.length===0'),'Pause did not stop sources')
            target=page.evaluate("Math.min(.5,end()/3)")
            page.locator('#seek').evaluate('(el,v)=>{el.value=String(v);el.dispatchEvent(new Event("input",{bubbles:true}));}',target)
            require(abs(page.evaluate('current()')-target)<.02,'Seek position differs')
            page.locator('#mixer input').first.evaluate('(el)=>{el.value="0";el.dispatchEvent(new Event("input",{bubbles:true}));}')
            require(page.evaluate('levels[0]===0'),'Mixer state differs')
            tempo=page.evaluate('Math.round(manifest.metadata.bpm*1.2)');page.locator('#tempo').fill(str(tempo));page.locator('#tempo').dispatch_event('change')
            require(abs(page.evaluate('rate')-page.evaluate('Number(document.getElementById("tempo").value)/manifest.metadata.bpm'))<1e-8,'Tempo mismatch')
            page.locator('#from').fill('1');page.locator('#to').fill('1');page.locator('#loop').click()
            require(page.evaluate('loop[0]===manifest.metadata.starts[0]&&loop[1]===manifest.metadata.starts[1]&&position===loop[0]'),'Loop range differs')
            page.locator('#click').check();page.locator('#play').click();wait('()=>playing&&clickNodes.length>0&&gains[0].gain.value===0')
            require(page.evaluate('sources.every(s=>Math.abs(s.playbackRate.value-rate)<.00001)'),'Tempo not applied to audio sources')
            # Exercise wrap with the actual audio clock and chosen first bar.
            wait('()=>current()>loop[0]+Math.min(.12,(loop[1]-loop[0])/3)')
            wall=page.evaluate('wall');limit=int((page.evaluate('(loop[1]-loop[0])/rate')+3)*1000)
            wait('previous=>wall>previous',seconds=max(5,limit/1000),arg=wall)
            require(page.evaluate('playing&&current()<loop[1]'),'Loop did not restart on actual audio clock')
            page.locator('#lock').click();require(page.locator('#player').is_hidden() and page.evaluate('manifest===null&&buffers.length===0&&!playing'),'Lock failed to clear decoded assets')
            return {'format':'ueben-preview-controls-1','origin':client.site,'source':source,'package':candidate,'controls':{k:True for k in ('decode_all_stems','play_pause','seek','loop','tempo','mixer','metronome','lock')}}
        except Exception as exc:
            state=page.locator('#status').text_content(timeout=1000) if page.locator('#status').count() else 'No preview status'
            raise RuntimeError('Preview browser acceptance failed: '+str(state)+'; '+','.join(errors)) from exc
        finally:browser.close()
