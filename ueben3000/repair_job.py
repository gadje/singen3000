"""Offline child for a retained native candidate; does not approve or publish."""
import gc
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

def main(runtime,input_path,source,output,*,context_only=False):
    if not __debug__:raise RuntimeError('Assertions required')
    os.umask(0o077)
    sys.path[:0]=[str(runtime),str(Path(__file__).resolve().parent)]
    from job_format import require_native,job_id
    from worker import check_output
    job=require_native(json.loads(input_path.read_text()));ident=job_id(job)
    original=check_output(source,job,ident,allow_review_flags=True)
    from native_integrity import verify
    fingerprints=verify(runtime)
    if fingerprints!=original['native_model_fingerprints']:
        raise ValueError('Retained candidate graph fingerprints differ from current runtime')
    # Lock the repair-only class to the exact installed native source plus the
    # one narrow opt-in consonant cap. Detect future model code drift before any
    # inference; do not overwrite the persistent runtime.
    installed=(runtime/'d3_native.py').read_text().rstrip()
    expected='# Repair-only copy of runtime/d3_native.py; optional per-group consonant cap.\n'+installed
    expected=expected.replace('def synth(self,syllables,ph,steps=20):','def synth(self,syllables,ph,steps=20,consonant_caps=None):')
    expected=expected.replace('for (_,ps,_),n in zip(group,gd):','for (group_start,ps,_),n in zip(group,gd):')
    cap='cap=min(n-len(vi),max(len(ci),round(.40*n)))'
    expected=expected.replace(cap,cap+'\n                    if consonant_caps and group_start in consonant_caps:\n                        cap=min(cap,max(len(ci),consonant_caps[group_start]))')
    if expected.rstrip()!=(Path(__file__).with_name('repair_d3.py')).read_text().rstrip():
        raise ValueError('Repair native code differs from verified base and scoped cap')
    # Import same locked native graphs; repair-only copy adds opt-in cap.
    from repair_d3 import D3,r as renderer
    from native_repair import repair_part,scan,ids
    from rest_cleanup import rest_envelope
    import numpy as np
    from scipy.io.wavfile import read,write
    report=json.loads(json.dumps(original));initial=0;remaining=0;accepted=0
    for part,pr in zip(job['parts'],report['parts']):
        name=part['part'];voice=renderer.ASSIGNMENTS[name]
        src=source/pr['file'];dest=output/pr['file']
        rate,pcm=read(src);stem=pcm.astype(np.float32)/32767
        before=scan(stem,part)
        if ids(before)!=ids(pr['sustained_flags']):raise ValueError('Original PCM flags do not match report')
        initial+=len(before)
        if before:
            model=D3(voice)
            if (model.v.sr,model.v.hop)!=(job['sample_rate'],job['hop_size']):raise ValueError('Model timeline mismatch')
            y,after,repairs=repair_part(stem,part,voice,model,pr,rest_envelope,context_only=context_only)
            del model;gc.collect()
        else:y,after,repairs=stem,before,[]
        if repairs:
            write(dest,rate,np.rint(y*32767).astype(np.int16))
            _,q=read(dest)
            if ids(scan(q.astype(np.float32)/32767,part))!=ids(after):raise ValueError('Post-encoding QA mismatch')
            # Keep original native report as well as native prediction metadata
            # from every accepted targeted repair in the new candidate.
            pr.setdefault('repair_history',[]).append({'source_sha256':pr['sha256'],'initial_flags':before,'repairs':repairs})
            for entry in repairs:pr['native'].extend(entry['native'])
            pr['sustained_flags']=after
            with dest.open('rb') as f:pr['sha256']=hashlib.file_digest(f,'sha256').hexdigest()
            accepted+=len(repairs)
        else:
            if ids(after)!=ids(before):raise ValueError('Flags changed without an accepted repair')
            shutil.copyfile(src,dest)
        remaining+=len(after)
        print(f'{name}: {len(before)} -> {len(after)} review flags; {len(repairs)} accepted repairs',flush=True)
    report.setdefault('repair_rounds',[]).append({'initial_flags':initial,'remaining_flags':remaining,'accepted_patches':accepted})
    (output/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    check_output(output,job,ident,allow_review_flags=True)
    print(f'TARGETED_REPAIR_COMPLETE: {initial} -> {remaining} flags; {accepted} patches',flush=True)

if __name__=='__main__':
    if len(sys.argv) not in (5,6) or len(sys.argv)==6 and sys.argv[5]!='--native-context-only':raise SystemExit('usage: repair_job.py RUNTIME INPUT_JSON SOURCE_OUTPUT NEW_OUTPUT [--native-context-only]')
    main(*(Path(x).resolve() for x in sys.argv[1:5]),context_only=len(sys.argv)==6)
