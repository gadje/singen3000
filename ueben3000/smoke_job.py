"""Generate an original two-note technical test, not a choir score."""
import hashlib
import json
from pathlib import Path

manifest = json.loads((Path(__file__).parent / 'runtime/runtime-manifest.json').read_text())
parts = []
for part, voice_name, lang in [('S1','Shisakune Symphonic',1), ('S2','Shisakune Smooth',1), ('A2','TIGER Disco',None), ('T','Kiiro Soft',1), ('B','Alex Floarea Awaken',5)]:
    v = next(x for x in manifest['voices'] if x['voice'] == voice_name)
    hz = v['expected_hz']
    parts.append({'part':part,'phrases':[{'start_frame':0,'phonemes':v['phonemes'],'durations':[18,7,78,7,78,18], 'f0_runs':[[18,0],[85,hz[0]],[85,hz[1]],[18,0]],'language_ids':None if lang is None else [0,lang,lang,lang,lang,0]}]})
print(json.dumps({'schema_version':1,'title':'Synthetic two-note la-la smoke test','source_sha256':hashlib.sha256(b'original synthetic probe').hexdigest(),'score_verified':True,'render_permission_confirmed':True,'reviewed_by':'synthetic technical test','sample_rate':44100,'hop_size':512,'frames_total':206,'parts':parts},indent=2))
