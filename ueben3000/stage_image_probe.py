"""No-network smoke of the real overlay dependencies, as non-root user."""
import os,subprocess
from pathlib import Path
import numpy,scipy,onnxruntime,google.auth
from PIL import Image
from playwright.sync_api import sync_playwright
from pipeline_compile import native_profile
from stage_executor import STAGES
from fly_production_boot import parse_activation
from fly_budget_audit import audit
from runtime.native_integrity import verify

def main():
    assert os.getuid()==10001 and not any(os.environ.get(k) for k in ('FLY_API_TOKEN','OPENAI_API_KEY','UEBEN_STAGE_SERVICES'))
    assert native_profile()['format']=='ueben-native-profile-1'
    assert 'publish' not in STAGES and 'live_verify' not in STAGES
    try:parse_activation('', '')
    except ValueError:pass
    else:raise AssertionError('Unapproved production activation accepted')
    for cmd in (['pdfinfo','-v'],['pdftoppm','-v'],['ffmpeg','-version'],['node','--version'],['node','--input-type=module','-e',"await import('./site-integration/worker/pieces.js'); await import('./site-source/worker/pieces.js')"]):
        subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,args=['--no-sandbox','--autoplay-policy=no-user-gesture-required'])
        page=browser.new_page(viewport={'width':390,'height':844})
        page.set_content('<button id="test">test</button>')
        page.locator('#test').click()
        assert page.evaluate('''async () => {
          const ctx = new AudioContext();
          await ctx.resume();
          const buffer=ctx.createBuffer(1,2400,24000);
          const source=ctx.createBufferSource(); source.buffer=buffer;
          source.connect(ctx.destination); source.start();
          return ctx.state==='running' && buffer.duration===0.1;
        }''')
        browser.close()
    print('STAGE_IMAGE_SMOKE_OK: real browser and audio context, Poppler, ffmpeg, native imports, profile; no private data')
if __name__=='__main__':main()
