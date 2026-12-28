"""Offline child: render only reviewed native syllables with the approved profile."""
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_voiced_runs(audio, runs, sr, hop, part):
    """Return checked/skipped note counts; fail closed on sustained pitch/dropout."""
    import numpy as np
    from scipy.signal import correlate
    checked_runs=0; short_runs=0
    offset=0
    for frames,hz in runs:
        if hz>0:
            if frames<24: short_runs+=1
            else:
                width=min(14,frames//3)
                for at in (offset+frames//4-width//2,offset+3*frames//4-width//2):
                    seg=audio[at*hop:(at+width)*hop].astype(np.float64)
                    rms=float(np.sqrt(np.mean(seg*seg)));seg-=seg.mean()
                    ac=correlate(seg,seg,method='fft')[len(seg)-1:]
                    lo=max(1,round(sr/hz*.82));hi=min(len(ac)-1,round(sr/hz*1.2))
                    if not np.isfinite(rms) or rms<=.001 or hi<=lo or ac[0]<=0: raise ValueError(f'{part}: silent sustained note')
                    lag=lo+int(np.argmax(ac[lo:hi+1]));cents=1200*np.log2(sr/lag/hz)
                    if abs(cents)>100 or ac[lag]/ac[0]<.20: raise ValueError(f'{part}: sustained note failed pitch/periodicity check')
                checked_runs+=1
        offset+=frames
    return checked_runs,short_runs


def main(runtime, input_path, output):
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    os.umask(0o077)
    # Python -I excludes the source directory; load both trusted files explicitly.
    validation = load('job_format', Path(__file__).with_name('job_format.py'))
    job = validation.require_native(json.loads(input_path.read_text()))
    # Python -I excludes project modules; only the trusted code directory and
    # installed runtime, never the job's folder, are introduced to sys.path.
    sys.path[:0] = [str(runtime), str(Path(__file__).resolve().parent)]
    from native_integrity import verify
    fingerprints = verify(runtime)
    from d3_native import D3, r as renderer  # installs seccomp before ONNX import
    from rest_cleanup import rest_envelope
    from native_render import render_part
    import numpy as np
    from scipy.io.wavfile import write
    import gc
    total=job['frames_total']*job['hop_size']
    report={'schema_version':2,'synthesis_profile':validation.PROFILE,
            'job_id':validation.job_id(job),'sample_rate':job['sample_rate'],
            'samples_per_part':total,'native_model_fingerprints':fingerprints,'parts':[]}
    bars=[frame*job['hop_size']/job['sample_rate'] for frame in job['bar_frames']]
    profile=json.loads((runtime/'synthesis-quality.json').read_text())
    if profile.get('profile_id')!=validation.PROFILE:raise ValueError('Native quality profile mismatch')
    for part in job['parts']:
        name=part['part']; voice_name=renderer.ASSIGNMENTS[name]
        model=D3(voice_name); v=model.v
        if (v.sr,v.hop)!=(job['sample_rate'],job['hop_size']): raise ValueError('Voice sample rate/hop does not match timeline')
        expected=profile['variance']['model_parameters'][voice_name]
        if set(model.variance.names)!=set(expected):raise ValueError('Wrong native model controls')
        stem,qa,peak,gain,level=render_part(model,part,total,bars,rest_envelope)
        if not qa: raise ValueError('No native predictions recorded')
        for q in qa:
            if q.get('duration_predictor_calls')!=1 or q.get('pitch_predictor_calls')!=1:
                raise ValueError('Missing native duration/pitch prediction')
            if q.get('variance_predictor_calls')!=(1 if expected else 0) or set(q.get('variance_parameters',[]))!=set(expected):
                raise ValueError('Missing native variance prediction')
        checked=short=0; flags=[]
        for index,note in enumerate(validation.note_grid(part)):
            a,b=note['start_frame'],note['end_frame']
            freq=440*2**((note['midi']-69)/12)
            try:
                c,n=check_voiced_runs(stem[a*v.hop:b*v.hop],[[b-a,freq]],v.sr,v.hop,name)
                checked+=c;short+=n
            except ValueError as exc:
                if b-a<24: raise
                reason=str(exc)
                if reason==f"{name}: silent sustained note": flag="silent"
                elif reason==f"{name}: sustained note failed pitch/periodicity check": flag="pitch-or-periodicity"
                else: raise
                checked+=1;flags.append({"note_index":index,"reason":flag})
        path=output/f'{name}.wav'
        write(path,v.sr,np.rint(stem*32767).astype(np.int16))
        with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
        report['parts'].append({'part':name,'voice':voice_name,'version':v.version,'file':path.name,'samples':total,
           'peak_before_gain':peak,'gain':gain,'pre_gain_median_rms':level,'sha256':digest,
           'checked_sustained_runs':checked,'short_runs_requiring_review':short,'sustained_flags':flags,
           'native_duration_model_speaker':model.dur.speaker,'native_pitch_model_speaker':model.pitch.speaker,
           'variance_file_sha256':model.variance.files,'score_aware_rest_cleanup':True,'native':qa})
        print(f'{name}: {voice_name}, {total} samples, {checked} sustained notes, {short} review-only short notes, {len(flags)} sustained flags',flush=True)
        del stem,model,v
        gc.collect()
    (output/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('usage: render_job.py RUNTIME INPUT_JSON OUTPUT_DIR')
    main(*(Path(x).resolve() for x in sys.argv[1:]))
