"""One private non-musical review across real loopback Worker/D1/R2 and SQLite."""
import os
from pathlib import Path
import tempfile
from pipeline import Pipeline
from review_exchange import decrypt,verify_evidence,correction_packet,encrypt,apply_correction
from review_client import Relay,exact_offer,sync_worker
from test_review_exchange import keypair,make_review

origin=os.environ["UEBEN_TEST_RELAY"]
worker=Relay(origin,os.environ["UEBEN_TEST_WORKER"],local_test=True)
dot=Relay(origin,os.environ["UEBEN_TEST_DOT"],local_test=True)
dot_priv,dot_pub=keypair();worker_priv,worker_pub=keypair()
with tempfile.TemporaryDirectory() as d:
    p=Pipeline(Path(d))
    ident,job=make_review(p)
    # First offer succeeded remotely, process lost acknowledgement.
    exact=exact_offer(p,ident,dot_pub);worker.offer(ident,exact)
    p.close();p=Pipeline(Path(d))
    assert sync_worker(p,worker,dot_pub,worker_priv)=={"offered":1,"consumed":0}
    assert [r["id"] for r in dot.request("pending")["reviews"]]==[ident]
    raw,sha=dot.request("evidence",ident)
    assert raw==exact
    packet=decrypt(ident,"evidence",raw,dot_priv)
    e,_=verify_evidence(ident,packet)
    corrected=correction_packet(ident,packet["evidence_sha"],packet["input_sha"],b"reviewed original fixture")
    raw=encrypt(ident,"correction",corrected,worker_pub)
    dot.correct(ident,raw);dot.correct(ident,raw)
    # Simulate crash after local correction commit but before remote consume.
    apply_correction(p,ident,corrected)
    p.close();p=Pipeline(Path(d))
    assert sync_worker(p,worker,dot_pub,worker_priv)=={"offered":0,"consumed":1}
    assert p.stage(job,"source")["state"]=="pending"
    assert worker.request("status",ident)["state"]=="consumed"
    assert sync_worker(p,worker,dot_pub,worker_priv)=={"offered":0,"consumed":0}
    assert not p.pending_reviews()
    p.close()
print("Private evidence and correction recovered through restart, without duplicate approval")
