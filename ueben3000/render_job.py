"""Offline child: render reviewed model-ready phrases using the legacy engine."""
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
    job = validation.validate(json.loads(input_path.read_text()))
    renderer = load('legacy_renderer', runtime / 'renderer.py')  # installs seccomp before ONNX import
    import numpy as np
    from scipy.io.wavfile import write
    import gc
    total = job['frames_total'] * job['hop_size']
    report = {'schema_version': 1, 'job_id': validation.job_id(job), 'sample_rate': job['sample_rate'], 'samples_per_part': total, 'parts': []}
    for part in job['parts']:
        name = part['part']
        voice_name = renderer.ASSIGNMENTS[name]
        v = renderer.Voice(voice_name)
        if (v.sr, v.hop) != (job['sample_rate'], job['hop_size']):
            raise ValueError('Voice sample rate/hop does not match timeline')
        stem = np.zeros(total, np.float32)
        checked_runs=0; short_runs=0
        for phrase in part['phrases']:
            f0 = np.repeat(np.array([r[1] for r in phrase['f0_runs']], dtype=np.float32), [r[0] for r in phrase['f0_runs']])
            pad=job.get('context_padding_frames',0)
            if pad:
                if 'SP' not in v.ph: raise ValueError('Model has no verified SP context token')
                langs=phrase.get('language_ids')
                padded=v.synth(['SP',*phrase['phonemes'],'SP'],[pad,*phrase['durations'],pad],np.pad(f0,pad),None if langs is None else [0,*langs,0])
                audio=padded[pad*v.hop:(pad+len(f0))*v.hop]
            else:
                audio = v.synth(phrase['phonemes'], phrase['durations'], f0, phrase.get('language_ids'))
            if not np.isfinite(audio).all() or float(np.max(np.abs(audio))) <= 0.0001:
                raise ValueError(f'{name}: invalid or silent phrase')
            checked,short=check_voiced_runs(audio,phrase['f0_runs'],v.sr,v.hop,name)
            checked_runs+=checked; short_runs+=short
            start = phrase['start_frame'] * v.hop
            stem[start:start+len(audio)] = audio
        peak = float(np.max(np.abs(stem)))
        if not 0.0001 < peak < 5:
            raise ValueError(f'{name}: invalid peak')
        gain = min(1., .98 / peak)
        path = output / f'{name}.wav'
        write(path, v.sr, np.rint(stem * gain * 32767).astype(np.int16))
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        report['parts'].append({'part': name, 'voice': voice_name, 'version': v.version, 'file': path.name, 'samples': total, 'peak_before_gain': peak, 'gain': gain, 'sha256': digest, 'checked_sustained_runs': checked_runs, 'short_runs_requiring_review': short_runs})
        print(f'{name}: {voice_name}, {total} samples', flush=True)
        del stem, v, audio, f0
        gc.collect()
    (output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('usage: render_job.py RUNTIME INPUT_JSON OUTPUT_DIR')
    main(*(Path(x).resolve() for x in sys.argv[1:]))
