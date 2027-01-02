"""Actual private relay HTTP and durable worker, all ephemeral synthetic keys."""
import base64,os,tempfile,time,copy
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from pipeline import Pipeline,digest
from review_exchange import encode,evidence_packet,encrypt
from review_client import Relay,exact_offer
from review_recovery import challenge,renewal_challenge,prepare,acknowledge,fingerprint,sha
from review_recovery_client import RecoveryRelay,receive
from test_review_exchange import make_review,keypair

def main():
 origin=os.environ['UEBEN_TEST_RELAY'];worker=os.environ['UEBEN_TEST_WORKER'];dot=os.environ['UEBEN_TEST_DOT'];deployment=os.environ['UEBEN_TEST_DEPLOYMENT']
 owner=serialization.load_pem_private_key(os.environ['UEBEN_TEST_OWNER_PRIVATE'].encode(),password=None)
 pub=owner.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo);owner_sha=fingerprint(owner.public_key());old_priv,old_pub=keypair();new_priv,new_pub=keypair()
 wr=Relay(origin,worker,local_test=True);dr=Relay(origin,dot,local_test=True);rw=RecoveryRelay(origin,worker,local_test=True);rd=RecoveryRelay(origin,dot,local_test=True)
 def signed(b):return {'body':b,'signature':base64.b64encode(owner.sign(encode(b))).decode()}
 with tempfile.TemporaryDirectory() as d:
  p=Pipeline(Path(d));ident,job=make_review(p);original=exact_offer(p,ident,old_pub);wr.offer(ident,original);p.acknowledge_review(ident,digest({'id':ident,'sha':sha(original)}))
  at=int(time.time());a=signed(challenge(p,ident,new_pub,deployment,at=at-100,lifetime=5,nonce='2'*64))
  raw,h,au=prepare(p,wr,a,new_pub,pub,owner_sha,deployment,at=at-100)
  bad=copy.deepcopy(a);bad['body']['source_sha']='0'*64
  for relay,auth in [(rw,bad),(rd,a)]:
   try:relay.offer(auth,raw);raise AssertionError('Unauthorized recovery offer succeeded')
   except RuntimeError as e:assert '403' in str(e)
  try:rw.offer(a,raw);raise AssertionError('Expired first offer succeeded')
  except RuntimeError as e:assert '403' in str(e)
  renewed=signed(renewal_challenge(p,rw,ident,1,deployment,at=at,nonce='4'*64))
  same,h2,au2=prepare(p,wr,renewed,new_pub,pub,owner_sha,deployment,at=at,recovery_relay=rw)
  assert (same,h2)==(raw,h) and au2!=au
  a=renewed
  # Commit once, emulate lost acknowledgement and read back exact receipt.
  r=rw.offer(a,raw);assert r==rw.request('status',ident,1)==rw.offer(a,raw)
  assert acknowledge(p,a,r)==acknowledge(p,a,r)
  assert dr.request('evidence',ident)[0]==original and p.artifact(sha(original)).read_bytes()==original
  packet,receipt=receive(rd,ident,new_priv,pub,owner_sha,deployment)
  assert packet==evidence_packet(p,ident) and receipt==r and p.stage(job,'source')['state']=='held'
  try:receive(rd,ident,old_priv,pub,owner_sha,deployment);raise AssertionError('Old key received new evidence')
  except ValueError:pass
  try:rw.request('evidence',ident,1);raise AssertionError('Worker got reviewer recovery')
  except RuntimeError as e:assert '403' in str(e)
  # Recovery v2 preserves v1 and becomes latest, old reissue inaccessible via latest.
  a2=signed(challenge(p,ident,new_pub,deployment,at=int(time.time()),nonce='3'*64));raw2,h2,_=prepare(p,wr,a2,new_pub,pub,owner_sha,deployment)
  r2=rw.offer(a2,raw2);acknowledge(p,a2,r2);assert r2['version']==2 and r2['previous_sha']==h
  assert p.artifact(h).read_bytes()==raw and dr.request('evidence',ident)[0]==original
  try:rd.request('evidence',ident,1);raise AssertionError('Older version unexpectedly current')
  except RuntimeError as e:assert '409' in str(e)
  assert receive(rd,ident,new_priv,pub,owner_sha,deployment)[0]==packet
  # Mark original relay withdrawn, never implicitly reopen or approve review.
  wr.withdraw(ident,sha(original));assert p.stage(job,'source')['state']=='held'
  try:rd.request('latest',ident);raise AssertionError('Withdrawn review was reissued')
  except RuntimeError as e:assert '409' in str(e)
  p.close()
if __name__=='__main__':main()
