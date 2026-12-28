"""Original two-note, five-voice technical native test (no score source)."""
import hashlib,json
from job_format import PROFILE,require_native
parts=[]
for part,midis in [('S1',(62,64)),('S2',(62,64)),('A2',(62,64)),('T',(50,52)),('B',(50,52))]:
    parts.append({'part':part,'syllables':[{'phonemes':['l','aa'],'nucleus':1,'language':'en','notes':[{'start_frame':i*86+18,'end_frame':(i+1)*86+18,'midi':m}]} for i,m in enumerate(midis)]})
job={'schema_version':2,'synthesis_profile':PROFILE,'title':'Synthetic two-note la-la smoke test','source_sha256':hashlib.sha256(b'original synthetic native probe').hexdigest(),'score_verified':True,'render_permission_confirmed':True,'reviewed_by':'synthetic technical test','sample_rate':44100,'hop_size':512,'frames_total':208,'bar_frames':[0,104,208],'parts':parts}
print(json.dumps(require_native(job),indent=2))
