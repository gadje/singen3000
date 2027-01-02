"""Run an installed, trusted Audiveris locally; output is explicitly unreviewed."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile

from score_xml import digest, need, load_xml


def run(source, out, executable):
    os.umask(0o077)
    source=source.resolve(); executable=executable.resolve(); out=out.resolve()
    need(source.is_file() and 0<source.stat().st_size<=20*1024*1024,'Expected PDF up to 20 MiB')
    with source.open('rb') as f: need(f.read(5)==b'%PDF-','Not a PDF')
    need(executable.is_file() and os.access(executable,os.X_OK),'Provide the locally installed Audiveris executable')
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    work=out/'work'; work.mkdir(); home=out/'home'; home.mkdir()
    original=out/'input.pdf'; shutil.copyfile(source,original)
    # No account credentials, proxy tokens or API keys inherited. Audiveris is a local executable;
    # for production run this entire step in a network-isolated, low-privilege Linux container/VM.
    env={'PATH':os.defpath,'HOME':str(home),'LANG':'C.UTF-8','LC_ALL':'C.UTF-8','TMPDIR':str(work)}
    log=out/'audiveris.log'
    with log.open('w') as stream:
        result=subprocess.run([str(executable),'-batch','-transcribe','-export','-output',str(work),'--',str(original)],cwd=work,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=1800)
    exports=[p for p in work.rglob('*') if p.is_file() and p.suffix.lower() in ('.xml','.mxl','.musicxml')]
    valid=[]
    for path in exports:
        try: load_xml(path); valid.append({'file':str(path.relative_to(out)),'sha256':digest(path)})
        except (ValueError,OSError,ET.ParseError,zipfile.BadZipFile): pass
    receipt={'format':'ueben-omr-draft-1','source_sha256':digest(original),'exit_code':result.returncode,'review_required':True,'exports':valid,'log':'audiveris.log'}
    (out/'omr-draft.json').write_text(json.dumps(receipt,indent=2)+'\n')
    need(result.returncode==0 and len(valid)==1,'Audiveris did not produce exactly one valid score; inspect the private draft/log manually')
    print('Unreviewed MusicXML draft created; compare staff by staff against the original PDF.')
    return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('source',type=Path); p.add_argument('--out',required=True,type=Path); p.add_argument('--audiveris',required=True,type=Path); a=p.parse_args(); run(a.source,a.out,a.audiveris)
