"""Private acceptance handoff using original technical fixture only."""
import hashlib,io,json,tempfile,unittest,zipfile
from pathlib import Path
from pipeline import Pipeline
from legacy_preview_probe import extract_archive,prepare_request
from review_exchange import correction_packet,apply_correction
from score_prepare import data_sha
from job_format import PROFILE
from test_package_split import png
def fixture(extra=False):
 sr,hop,total=44100,512,208;source=hashlib.sha256(b'original technical fixture').hexdigest()
 notes=[{'start_frame':18,'end_frame':104,'midi':60},{'start_frame':104,'end_frame':190,'midi':62}]
 meta={'format':'Singen3000-1','sha256':source,'title':'Technical fixture','composer':'Test fixture','bpm':60,'voices':['S1'],'starts':[0,total*hop/sr],'printedBars':[1],'marks':[[1,.5],[2,.5]],'music':[[n['start_frame']*hop/sr,(n['end_frame']-n['start_frame'])*hop/sr,0,[n['midi']]] for n in notes]}
 job={'schema_version':2,'synthesis_profile':PROFILE,'title':meta['title'],'source_sha256':source,'score_verified':True,'render_permission_confirmed':True,'reviewed_by':'technical fixture','sample_rate':sr,'hop_size':hop,'frames_total':total,'bar_frames':[0,total],'parts':[{'part':'S1','syllables':[{'phonemes':['aa'],'language':'en','nucleus':0,'notes':[n]} for n in notes]}],'player_metadata_sha256':data_sha(meta)}
 image=png();layout={'format':'ueben-layout-1','source_sha256':source,'layout_verified':True,'distribution_permission_confirmed':True,'reviewed_by':'technical fixture','systems':[{'file':'system-01.png','sha256':hashlib.sha256(image).hexdigest(),'bar_positions':[0,1]}]}
 out=io.BytesIO()
 with zipfile.ZipFile(out,'w') as z:
  for name,value in [('reviewed-job.json',job),('player-metadata.json',meta),('layout/layout.json',layout)]:z.writestr(name,json.dumps(value))
  z.writestr('layout/system-01.png',image)
  if extra:z.writestr('layout/../../invalid','test')
 return job,out.getvalue()
class Legacy(unittest.TestCase):
 def test_exact_input_and_isolated_review_handoff(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);job,raw=fixture();h=hashlib.sha256(raw).hexdigest();facts=extract_archive(raw,job,d/'archive',h);self.assertEqual(facts['notes'],2)
   p=Pipeline(d/'ledger')
   try:
    ident,r=prepare_request(p,job,h);self.assertIsNone(r);row=p.db.execute('SELECT * FROM review_outbox WHERE job=?',(ident,)).fetchone()
    idem,r=prepare_request(p,job,h);self.assertEqual(idem,ident);self.assertIsNone(r);self.assertEqual(p.db.execute('SELECT count(*) FROM review_outbox').fetchone()[0],1)
    correction=correction_packet(row['id'],row['evidence_sha'],row['input_sha'],raw);apply_correction(p,row['id'],correction)
    self.assertEqual(prepare_request(p,job,h),(ident,raw));self.assertEqual(p.stage(ident,'source')['state'],'pending');self.assertEqual(p.stage(ident,'publish')['state'],'pending')
   finally:p.close()
 def test_changed_archive_and_path_traversal_refused(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);job,raw=fixture()
   with self.assertRaises(ValueError):extract_archive(raw,job,d/'wrong','0'*64)
   job,bad=fixture(extra=True)
   with self.assertRaises(ValueError):extract_archive(bad,job,d/'unsafe',hashlib.sha256(bad).hexdigest())
if __name__=='__main__':unittest.main()
