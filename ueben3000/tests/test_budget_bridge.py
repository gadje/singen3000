import datetime,json,tempfile,unittest,copy
from pathlib import Path
from pipeline import Pipeline,GATES,digest
from budget_bridge import snapshot_external,adopt,summarize
class Test(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name);self.prior=Pipeline(self.root/'old');self.new=Pipeline(self.root/'new');self.month=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m')
 def tearDown(self):
  self.prior.close();self.new.close();self.t.cleanup()
 def claim(self,p,source):
  j=p.register(source,'a'*64)[0]
  for stage in ('source','rights'):
   c=p.claim(stages=[stage]);data=stage.encode() if stage=='source' else json.dumps({'format':'ueben-rights-1','source_sha':source,'private_render_permission':True,'allow_remote_transcription':True}).encode()
   p.complete(j,stage,c['token'],{'job':j,'stage':stage,'input_sha':c['input_sha'],'artifact_sha':p.put_artifact(data),'checks':{k:True for k in GATES[stage]}})
  return j,p.claim(stages=['layout'])['token']
 def test_external_actual_and_uncertain_debits_count_once_across_ledgers(self):
  j,t=self.claim(self.prior,'b'*64);self.prior.set_budget(self.month,2_000_000,2_000_000)
  self.prior.reserve_api(j,'layout',t,'1'*64,1_500_000);self.prior.settle_api('1'*64,1_200_000)
  self.prior.reserve_api(j,'layout',t,'2'*64,500_000)
  receipt=snapshot_external(self.root/'old','c'*64);summary=summarize(receipt,self.month);self.assertEqual(summary['reserved_micros'],1_700_000);self.assertEqual(summary['unsettled'],1)
  self.assertTrue(adopt(self.new,receipt,locked_sha=digest(receipt)));self.assertFalse(adopt(self.new,receipt,locked_sha=digest(receipt)))
  j,t=self.claim(self.new,'b'*64);self.new.set_budget(self.month,5_000_000,2_000_000)
  self.assertEqual(self.new._api_spending(self.month,'b'*64),(1_700_000,1_700_000))
  with self.assertRaises((ValueError,RuntimeError)):self.new.reserve_api(j,'layout',t,'3'*64,300_001)
  with self.assertRaises(ValueError):self.new.api_preflight(j,'layout',t,'1'*64,'b'*64)
  self.new.reserve_api(j,'layout',t,'3'*64,300_000)
  self.assertEqual(self.new._api_spending(self.month,'b'*64),(2_000_000,2_000_000))
  self.assertEqual(self.prior.db.execute('SELECT COUNT(*) FROM api_reservation').fetchone()[0],2)
 def test_changed_or_overlapping_receipt_rejected(self):
  j,t=self.claim(self.prior,'b'*64);self.prior.set_budget(self.month,1000,1000);self.prior.reserve_api(j,'layout',t,'1'*64,500)
  r=snapshot_external(self.root/'old','c'*64);adopt(self.new,r,locked_sha=digest(r))
  changed=copy.deepcopy(r);changed['records'][0]['actual_micros']=100
  with self.assertRaises(ValueError):adopt(self.new,changed,locked_sha=digest(changed))
  second={**r,'ledger_scope_sha':'d'*64}
  with self.assertRaises(ValueError):adopt(self.new,second,locked_sha=digest(second))
if __name__=='__main__':unittest.main()
