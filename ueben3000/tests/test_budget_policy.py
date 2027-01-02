"""Synthetic budget migration: no provider, source downloads, or actual effects."""
import tempfile,unittest,datetime
from pathlib import Path
from pipeline import Pipeline,digest
from budget_policy import install_revision,validate_policy
class Policy(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.p=Pipeline(Path(self.t.name));self.month='2027-01';self.plan={'allow_paid':True,'monthly_micros':5000000,'per_source_micros':2000000};self.deploy='a'*64
  self.p.set_budget(self.month,5000000,2000000)
  self.p.db.execute('INSERT INTO api_external_receipts VALUES(?,?)',('b'*64,'c'*64));self.p.db.execute('INSERT INTO api_external_reservations VALUES(?,?,?,?,?,?,?)',('d'*64,'b'*64,'e'*64,self.month,1800000,1750000,None))
  self.v={'format':'ueben-budget-policy-1','base_plan_sha':digest(self.plan),'deployment_sha':self.deploy,'revision':1,'previous_policy_sha':None,'previous_monthly_micros':5000000,'previous_per_source_micros':2000000,'monthly_micros':20000000,'per_source_micros':2500000,'effective_month':self.month,'approval_sha':'f'*64}
 def tearDown(self):self.p.close();self.t.cleanup()
 def install(self,v,month=None,lock=None):return install_revision(self.p,month or self.month,self.plan,v,deployment_sha=self.deploy,locked_sha=lock or digest(v))
 def test_revise_without_changing_spend_and_future_months(self):
  before=self.p._api_spending(self.month,'e'*64);self.assertEqual(before,(1750000,1750000));self.assertEqual(self.install(self.v),(20000000,2500000));self.assertEqual(self.p._api_spending(self.month,'e'*64),before);self.assertEqual(tuple(self.p.db.execute('SELECT monthly_micros,default_score_micros FROM api_budget WHERE month=?',(self.month,)).fetchone()),(20000000,2500000));self.assertEqual(self.install(self.v),(20000000,2500000));self.assertEqual(self.install(self.v,'2027-02'),(20000000,2500000));self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM api_budget_policy_history').fetchone()[0],1)
 def test_reject_stale_wrong_scope_and_unknown_predecessor(self):
  for v in [{**self.v,'previous_monthly_micros':9000000},{**self.v,'base_plan_sha':'1'*64},{**self.v,'approval_sha':'invalid'},{**self.v,'per_source_micros':30000000}]:
   with self.assertRaises(ValueError):self.install(v)
  with self.assertRaises(ValueError):self.install(self.v,lock='9'*64)
  self.assertEqual(tuple(self.p.db.execute('SELECT monthly_micros,default_score_micros FROM api_budget WHERE month=?',(self.month,)).fetchone()),(5000000,2000000))
  self.install(self.v);v2={**self.v,'revision':2,'previous_policy_sha':digest(self.v),'previous_monthly_micros':20000000,'previous_per_source_micros':2500000,'monthly_micros':10000000,'per_source_micros':1500000,'approval_sha':'1'*64};self.assertEqual(self.install(v2),(10000000,1500000));self.assertEqual(self.p._api_spending(self.month,'e'*64),(1750000,1750000))
  with self.assertRaises(ValueError):self.install(self.v)
 def test_different_ledger_row_is_not_overwritten(self):
  self.p.set_budget(self.month,4000000,2000000)
  with self.assertRaises(ValueError):self.install(self.v)
  self.assertEqual(tuple(self.p.db.execute('SELECT monthly_micros,default_score_micros FROM api_budget WHERE month=?',(self.month,)).fetchone()),(4000000,2000000))
if __name__=='__main__':unittest.main()
