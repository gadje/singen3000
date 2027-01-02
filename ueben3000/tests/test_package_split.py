"""Original synthetic fixture only: gate, exact score-to-PCM packaging, 96 kbps."""
import hashlib,json,tempfile,unittest,struct,zlib,wave
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from job_format import PROFILE,job_id
from score_prepare import data_sha
from worker import connect,enqueue
from package_split import pack
from publish_split import checked

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def png():
    def chunk(k,b):return struct.pack('>I',len(b))+k+b+struct.pack('>I',zlib.crc32(k+b)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',8,8,8,0,0,0,0))+chunk(b'IDAT',zlib.compress((b'\x00'+b'\xff'*8)*8))+chunk(b'IEND',b'')
class PackageSplit(unittest.TestCase):
 def test_approval_and_full_timeline_gate(self):
    with tempfile.TemporaryDirectory() as d:
      root=Path(d);sr=44100;hop=512;total=208;source=hashlib.sha256(b'original synthetic score').hexdigest()
      meta={'format':'Singen3000-1','sha256':source,'title':'Technical fixture','composer':'Test fixture','bpm':60,'voices':['S1','A2'],'starts':[0,total*hop/sr],'printedBars':[1],'marks':[[1,.8],[2,.8]],'music':[]}
      parts=[];profile=json.loads((Path(__file__).resolve().parents[1]/'runtime/synthesis-quality.json').read_text());manifest=json.loads((Path(__file__).resolve().parents[1]/'runtime/runtime-manifest.json').read_text())
      for i,role in enumerate(meta['voices']):
       notes=[{'start_frame':a,'end_frame':b,'midi':60+i} for a,b in [(18,104),(104,190)]]
       parts.append({'part':role,'syllables':[{'phonemes':['aa'],'language':'en','nucleus':0,'notes':[n]} for n in notes]})
       for n in notes:meta['music'].append([n['start_frame']*hop/sr,(n['end_frame']-n['start_frame'])*hop/sr,i,[n['midi']]])
      meta['music'].sort();job={'schema_version':2,'synthesis_profile':PROFILE,'title':meta['title'],'source_sha256':source,'score_verified':True,'render_permission_confirmed':True,'reviewed_by':'synthetic fixture','sample_rate':sr,'hop_size':hop,'frames_total':total,'bar_frames':[0,total],'parts':parts,'player_metadata_sha256':data_sha(meta)}
      meta_path=root/'meta.json';meta_path.write_text(json.dumps(meta))
      image=root/'system.png';image.write_bytes(png());layout=root/'layout.json';layout.write_text(json.dumps({'format':'ueben-layout-1','source_sha256':source,'layout_verified':True,'distribution_permission_confirmed':True,'reviewed_by':'synthetic fixture','systems':[{'file':image.name,'sha256':digest(image),'bar_positions':[0,1]}]}))
      db=connect(root);ident,_=enqueue(db,job)
      out=root/'package'
      with self.assertRaises((ValueError,RuntimeError)):pack(root,ident,meta_path,layout,out)
      # Test-only mock native report with actual synthetic signal PCM; no
      # real score, real model inference or production approval is implied.
      dest=root/'outputs'/'synthetic';dest.mkdir(parents=True)
      reports=[]
      for p in parts:
       name=p['part'];voice=manifest['assignments'][name];version=next(v['version'] for v in manifest['voices'] if v['voice']==voice)
       pcm=np.zeros(total*hop,dtype=np.int16)
       for syl in p['syllables']:
        n=syl['notes'][0];a=n['start_frame']*hop;b=n['end_frame']*hop
        pcm[a:b]=np.rint(.08*32767*np.sin(2*np.pi*440*2**((n['midi']-69)/12)*np.arange(b-a)/sr)).astype(np.int16)
       f=dest/(name+'.wav')
       with wave.open(str(f),'wb') as w:w.setparams((1,2,sr,0,'NONE','not compressed'));w.writeframes(pcm.tobytes())
       params=profile['variance']['model_parameters'][voice]
       reports.append({'part':name,'file':f.name,'voice':voice,'version':version,'samples':total*hop,'sha256':digest(f),'checked_sustained_runs':2,'short_runs_requiring_review':0,'sustained_flags':[],'score_aware_rest_cleanup':True,'native_duration_model_speaker':'fixture','native_pitch_model_speaker':'fixture','variance_file_sha256':{'fixture':'0'*64} if params else {},'native':[{'duration_predictor_calls':1,'pitch_predictor_calls':1,'variance_predictor_calls':int(bool(params)),'variance_parameters':params}]})
      (dest/'report.json').write_text(json.dumps({'schema_version':2,'synthesis_profile':PROFILE,'job_id':ident,'sample_rate':sr,'samples_per_part':total*hop,'native_model_fingerprints':{'fixture':'0'*64},'parts':reports}))
      with db:db.execute("UPDATE jobs SET state='Approved',output=? WHERE id=?",(str(dest.relative_to(root)),ident))
      receipt=pack(root,ident,meta_path,layout,out)
      self.assertEqual(receipt['mp3_bitrate_kbps'],96);self.assertEqual(len(receipt['audio']),2)
      checked(out);self.assertTrue((out/'part-0.mp3').exists())
      # A private rehearsal preview carries NO distribution permission.
      private=json.loads(layout.read_text());private.update(distribution_permission_confirmed=False,private_preview_permission_confirmed=True);layout.write_text(json.dumps(private))
      private_out=root/'private-package'
      with self.assertRaises(ValueError):pack(root,ident,meta_path,layout,private_out)
      r=pack(root,ident,meta_path,layout,private_out,private_preview=True)
      self.assertIs(r['distribution_permission_confirmed'],False);self.assertIs(r['private_preview_only'],True)
      checked(private_out,private_preview=True)
      from publish_split import submit
      with self.assertRaises(ValueError):checked(private_out)
      with self.assertRaises(ValueError):submit(private_out,'https://example.invalid','1'*64,'2'*64)
      db.close()
if __name__=='__main__':unittest.main()
