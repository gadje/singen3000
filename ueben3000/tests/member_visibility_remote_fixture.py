"""Actual local D1/R2 member slot HTTP recovery and byte readback."""
import json,os
from pathlib import Path
from unittest.mock import patch
from member_visibility_client import VisibilityClient,MemberReadback,advance
from test_member_visibility import VisibilityProof

def main():
 back=os.environ['UEBEN_TEST_BACK'];front=os.environ['UEBEN_TEST_FRONT'];secret=os.environ['UEBEN_TEST_APPROVAL'];token=os.environ['UEBEN_TEST_LISTEN'];raw=Path(os.environ['UEBEN_TEST_MANIFEST']).read_bytes()
 fx=VisibilityProof('test_exact_receipt_chain_and_expected_member_cas');fx.setUp()
 try:
  fx.origin=back;fx.staging=front;fx.fill(manifest_bytes=raw)
  client=VisibilityClient(back,secret,local_test=True);reader=MemberReadback(back,front,token,local_test=True)
  assert client.status(fx.source) is None
  real=client.approve
  def lose(proof):real(proof);raise RuntimeError('Synthetic lost exact approval response')
  with patch.object(client,'approve',side_effect=lose):
   try:advance(fx.p,fx.job,client,reader);raise AssertionError('Lost response not simulated')
   except RuntimeError as e:assert 'Synthetic lost' in str(e)
  with patch.object(client,'approve',side_effect=AssertionError('Must reconcile exact slot, not repeat approval')):
   r=advance(fx.p,fx.job,client,reader)
  assert r['state']=='verified'
  result=json.loads(fx.p.artifact(r['result_sha']).read_text())
  assert result['package']==fx.package and result['audio']==json.loads(raw)['audio'] and result['private_access'] is True
  assert advance(fx.p,fx.job,client,reader)==r
 finally:fx.tearDown()
if __name__=='__main__':main()
