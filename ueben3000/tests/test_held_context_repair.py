"""Synthetic PCM + real private ledger, mock native attempt/relay (no model/API)."""
import hashlib,json,shutil,unittest
from unittest.mock import patch
import numpy as np
from scipy.io.wavfile import read,write
from job_format import note_grid
from native_repair import scan
from pipeline_native import do_render,do_audio_qa
from held_context_repair import attempt
from pipeline_runner import Runner
import test_pipeline_native as fixture

class Relay:
 def __init__(self,id,sha,conflict=False,lost=False):self.id=id;self.sha=sha;self.state='pending';self.calls=0;self.conflict=conflict;self.lost=lost
 def request(self,action,id):
  assert action=='status' and id==self.id;self.calls+=1
  if self.conflict and self.calls>1:self.state='corrected'
  return {'id':id,'state':self.state,'evidence_sha':self.sha}
 def withdraw(self,id,sha):
  assert self.state=='pending' and id==self.id and sha==self.sha;self.state='withdrawn'
  if self.lost:raise RuntimeError('lost ack')

class Held(unittest.TestCase):
 def setUp(self):
  self.f=fixture.Native('test_adopt_exact_native_after_lease_loss_and_package');self.f.setUp();self.p=self.f.p;self.j=self.f.job;self.root=self.f.root;self.ident=self.f.ident
  self.r=json.loads((self.f.output/'report.json').read_text());part=self.f.native['parts'][0];pr=self.r['parts'][0];wav=self.f.output/pr['file'];sr,pcm=read(wav);self.correct=pcm.copy();n=note_grid(part)[0];a=n['start_frame']*self.f.native['hop_size'];b=n['end_frame']*self.f.native['hop_size'];pcm[a:b]=np.rint(.08*32767*np.sin(2*np.pi*440*2**((n['midi']-69+5)/12)*np.arange(b-a)/sr)).astype(np.int16);write(wav,sr,pcm)
  pr['sha256']=hashlib.sha256(wav.read_bytes()).hexdigest();pr['sustained_flags']=scan(pcm.astype(np.float32)/32767,part);self.assertEqual(len(pr['sustained_flags']),1)
  (self.f.output/'report.json').write_text(json.dumps(self.r))
  with patch('runtime.native_integrity.verify',return_value={'test-only':'0'*64}):do_render(self.p,self.p.claim(stages=['render']),self.root)
  with patch('worker.repair',return_value=(1,1)):self.issue=do_audio_qa(self.p,self.p.claim(stages=['audio_qa']),self.root)
  self.assertEqual(self.p.stage(self.j,'audio_qa')['state'],'held');self.sha=self.p.put_artifact(b'fictional encrypted test ciphertext');self.p.db.execute('CREATE TABLE review_transfer(id TEXT PRIMARY KEY,envelope_sha TEXT NOT NULL)');self.p.db.execute('INSERT INTO review_transfer VALUES(?,?)',(self.issue,self.sha));self.p.acknowledge_review(self.issue,'d'*64)
 def tearDown(self):self.f.tearDown()
 def native_candidate(self,root,db,ident,*,context_only=False):
  self.assertTrue(context_only);dest=root/'outputs'/'new_synthetic';shutil.copytree(self.f.output,dest);part=self.f.native['parts'][0];r=json.loads((dest/'report.json').read_text());pr=r['parts'][0];wav=dest/pr['file'];sr,_=read(wav);write(wav,sr,self.correct)
  pr['repair_history']=[{'source_sha256':pr['sha256'],'initial_flags':pr['sustained_flags'],'repairs':[{'kind':'native-context-window'}]}];pr['sustained_flags']=[];pr['sha256']=hashlib.sha256(wav.read_bytes()).hexdigest();(dest/'report.json').write_text(json.dumps(r))
  with db:db.execute('UPDATE jobs SET output=? WHERE id=?',(str(dest.relative_to(root)),ident))
  return 1,0
 def test_strict_improvement_withdraws_and_only_reopens_qa(self):
  relay=Relay(self.issue,self.sha)
  with patch('worker.repair',side_effect=self.native_candidate) as mock:self.assertEqual(attempt(self.p,self.j,self.root,relay),'resolved');self.assertEqual(mock.call_count,1)
  self.assertEqual(relay.state,'withdrawn');self.assertEqual(self.p.stage(self.j,'audio_qa')['state'],'pending');self.assertEqual(self.p.stage(self.j,'package')['state'],'pending')
  out=Runner(self.p,self.root).run_one(['audio_qa']);self.assertEqual(out['state'],'done')
 def test_nochange_once_and_hold_retained(self):
  relay=Relay(self.issue,self.sha)
  with patch('worker.repair',return_value=(1,1)) as mock:
   self.assertEqual(attempt(self.p,self.j,self.root,relay),'nochange');self.assertEqual(attempt(self.p,self.j,self.root,relay),'nochange');self.assertEqual(mock.call_count,1)
  self.assertEqual(relay.state,'pending');self.assertEqual(self.p.stage(self.j,'audio_qa')['state'],'held')
 def test_competing_correction_restores_original(self):
  relay=Relay(self.issue,self.sha,conflict=True)
  with patch('worker.repair',side_effect=self.native_candidate):self.assertEqual(attempt(self.p,self.j,self.root,relay),'conflict')
  self.assertEqual(relay.state,'corrected');self.assertEqual(self.p.stage(self.j,'audio_qa')['state'],'held');self.assertEqual(self.f.db.execute('SELECT output FROM jobs WHERE id=?',(self.ident,)).fetchone()['output'],str(self.f.output.relative_to(self.root)))
 def test_lost_withdraw_ack_reconciles_without_second_render(self):
  relay=Relay(self.issue,self.sha,lost=True)
  with patch('worker.repair',side_effect=self.native_candidate) as mock:
   self.assertEqual(attempt(self.p,self.j,self.root,relay),'transport_pending');self.assertEqual(attempt(self.p,self.j,self.root,relay),'resolved');self.assertEqual(mock.call_count,1)
  self.assertEqual(self.p.stage(self.j,'audio_qa')['state'],'pending')

if __name__=='__main__':unittest.main()
