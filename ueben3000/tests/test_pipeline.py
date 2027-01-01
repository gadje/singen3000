import hashlib
import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from pipeline import Pipeline,DAG,GATES

class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.p=Pipeline(self.root)
        (self.root/"artifacts").mkdir()
        self.profile="a"*64
    def tearDown(self):
        self.p.close();self.tmp.cleanup()
    def artifact(self,data):
        if not isinstance(data,bytes):data=json.dumps(data,sort_keys=True).encode()
        h=hashlib.sha256(data).hexdigest()
        (self.root/"artifacts"/h).write_bytes(data)
        return h
    def register(self,source="b"*64,**kw):
        return self.p.register(source,self.profile,**kw)[0]
    def receipt(self,c):
        data=c["stage"].encode()
        if c["stage"]=="rights":
            source=self.p.db.execute("SELECT source_sha FROM pipeline_jobs WHERE id=?",(c["job"],)).fetchone()[0]
            data={"format":"ueben-rights-1","source_sha":source,"private_render_permission":True,"allow_remote_transcription":True}
        return {"job":c["job"],"stage":c["stage"],"input_sha":c["input_sha"],
                "artifact_sha":self.artifact(data),"checks":{x:True for x in GATES[c["stage"]]}}
    def complete(self,c):
        self.p.complete(c["job"],c["stage"],c["token"],self.receipt(c))
    def test_immutable_artifact_commits_and_detects_tamper(self):
        h=self.p.put_artifact(b"private checkpoint")
        self.assertEqual(self.p.artifact(h).read_bytes(),b"private checkpoint")
        self.assertEqual(self.p.put_artifact(b"private checkpoint"),h)
        self.p.artifact(h).write_bytes(b"tamper")
        with self.assertRaises(ValueError):self.p.put_artifact(b"private checkpoint")
    def test_priority_dedup_and_revision(self):
        new=self.register()
        first=self.register("c"*64,published_refresh=True)
        self.assertEqual(self.p.register("c"*64,self.profile),(first,False))
        self.assertEqual(self.p.claim()["job"],first)
        with self.assertRaises(ValueError):self.p.register("c"*64,"d"*64)
    def test_scheduled_distinct_source_window(self):
        normal=self.register("b"*64)
        priority=self.register("c"*64,published_refresh=True)
        third=self.register("d"*64)
        first=self.p.claim(scheduled=True,stages=["source"]);self.assertEqual(first["job"],priority)
        second=self.p.claim(scheduled=True,stages=["source"]);self.assertEqual(second["job"],normal)
        self.assertIsNone(self.p.claim(scheduled=True,stages=["source"]))
        self.complete(first);self.complete(second)
        # Running later stages doesn't consume another admission.
        self.assertEqual(self.p.claim(scheduled=True,stages=["rights"])["job"],priority)
        self.assertEqual(self.p.claim(scheduled=True,stages=["layout"])["job"],priority)
        self.p.close();self.p=Pipeline(self.root)
        self.assertIsNone(self.p.claim(scheduled=True,stages=["source"]))
        with patch("pipeline.now",return_value=first["expires"]+5*3600):
            self.assertEqual(self.p.claim(scheduled=True,stages=["source"])["job"],third)
        self.assertEqual(self.p.db.execute("SELECT COUNT(*) FROM pipeline_admissions").fetchone()[0],3)
    def test_dependency_dag_full_run(self):
        job=self.register()
        self.assertIsNone(self.p.claim(stages=["publish"]))
        stages=[]
        for _ in DAG:
            c=self.p.claim();stages.append(c["stage"]);self.complete(c)
        self.assertEqual(set(stages),set(DAG))
        self.assertIsNone(self.p.claim())
        self.assertEqual(self.p.stage(job,"live_verify")["state"],"done")
    def test_independent_stages_can_run_in_parallel(self):
        self.register()
        self.complete(self.p.claim())
        one=self.p.claim();two=self.p.claim()
        self.assertEqual({one["stage"],two["stage"]},{"rights","layout"})
        self.assertIsNone(self.p.claim())
        self.complete(one);self.complete(two)
        self.assertEqual(self.p.claim()["stage"],"transcribe")
    def test_fenced_and_missing_receipt(self):
        job=self.register();c=self.p.claim();r=self.receipt(c)
        with self.assertRaises(ValueError):self.p.complete(job,c["stage"],"stale",r)
        r["checks"].pop("source_hash")
        with self.assertRaises(ValueError):self.p.complete(job,c["stage"],c["token"],r)
        r=self.receipt(c);(self.root/"artifacts"/r["artifact_sha"]).write_bytes(b"damage")
        with self.assertRaises(ValueError):self.p.complete(job,c["stage"],c["token"],r)
    def test_dependency_tamper_blocks_following_stage(self):
        self.register();c=self.p.claim();r=self.receipt(c)
        self.p.complete(c["job"],c["stage"],c["token"],r)
        (self.root/"artifacts"/r["artifact_sha"]).write_bytes(b"damage")
        with self.assertRaises(ValueError):self.p.claim()
    def test_review_outbox_restart_and_correction(self):
        job=self.register();c=self.p.claim()
        e=self.artifact({"format":"ueben-review-evidence-1","job":job,"stage":c["stage"],
                         "input_sha":c["input_sha"],"artifacts":[self.artifact(b"private cropped evidence")],
                         "reason":"uncertain notation"})
        issue=self.p.hold(job,c["stage"],c["token"],e)
        self.assertEqual([x["id"] for x in self.p.pending_reviews()],[issue])
        self.assertIsNone(self.p.claim())
        other=self.register("d"*64)
        self.assertEqual(self.p.claim()["job"],other)
        self.p.close();self.p=Pipeline(self.root)
        self.p.acknowledge_review(issue,"f"*64)
        self.p.acknowledge_review(issue,"f"*64)
        self.assertFalse(self.p.pending_reviews())
        with self.assertRaises(ValueError):self.p.resolve(issue,e)
        wrong=self.artifact({"format":"ueben-review-correction-1","issue_id":issue,"input_sha":"d"*64,
                             "evidence_sha":e,"artifact_sha":self.artifact(b"wrong scope")})
        with self.assertRaises(ValueError):self.p.resolve(issue,wrong)
        corrected=self.artifact({"format":"ueben-review-correction-1","issue_id":issue,"input_sha":c["input_sha"],
                                 "evidence_sha":e,"artifact_sha":self.artifact(b"reviewed correction")})
        self.p.resolve(issue,corrected)
        new=self.p.claim(stages=["source"])
        self.assertEqual(new["job"],job)
        self.assertNotEqual(new["input_sha"],c["input_sha"])
        self.assertEqual(new["correction_sha"],corrected)
        self.assertEqual(self.p.stage(job,"source")["state"],"running")
    def test_expired_stage_needs_reconciliation(self):
        job=self.register();c=self.p.claim(lease_seconds=10)
        with patch("pipeline.now",return_value=c["expires"]+1):
            self.assertEqual(self.p.expire(),1)
            self.assertIsNone(self.p.claim())
            with self.assertRaises(ValueError):self.complete(c)
            proof=self.artifact({"job":job,"stage":c["stage"],"input_sha":c["input_sha"],"token":c["token"],"worker_stopped":True,"effect_absent":True})
            self.p.retry(job,c["stage"],c["token"],proof)
            second=self.p.claim(lease_seconds=10)
            self.assertEqual(second["attempt"],2)
            self.assertNotEqual(second["token"],c["token"])
            with self.assertRaises(ValueError):self.complete(c)
    def test_reconcile_success_without_duplicate_effect(self):
        job=self.register();c=self.p.claim(lease_seconds=10);r=self.receipt(c)
        with patch("pipeline.now",return_value=c["expires"]+1):
            self.p.expire()
            self.p.complete(job,c["stage"],c["token"],r,reconciled=True)
        self.assertEqual(self.p.stage(job,c["stage"])["state"],"done")
        self.assertEqual(self.p.claim()["stage"],"rights")
    def test_conservative_budget_and_duplicate_request(self):
        job=self.register();self.complete(self.p.claim())
        self.complete(self.p.claim(stages=["rights"]))
        c=self.p.claim(stages=["layout"])
        with self.assertRaises(ValueError):self.p.reserve_api(job,"layout",c["token"],"1"*64,100)
        month=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m")
        self.p.set_budget(month,1000,600)
        self.p.reserve_api(job,"layout",c["token"],"1"*64,400)
        with self.assertRaises(ValueError):self.p.reserve_api(job,"layout",c["token"],"1"*64,100)
        with self.assertRaises(ValueError):self.p.reserve_api(job,"layout",c["token"],"2"*64,300)
        self.p.settle_api("1"*64,200)
        self.p.reserve_api(job,"layout",c["token"],"2"*64,300)
        self.p.close();self.p=Pipeline(self.root)
        with self.assertRaises(ValueError):self.p.reserve_api(job,"layout",c["token"],"3"*64,200)
        self.p.settle_api("2"*64,150)
        self.p.reserve_api(job,"layout",c["token"],"3"*64,200)
        with self.assertRaises(ValueError):self.p.settle_api("2"*64,151)
    def test_monthly_budget_shared_across_jobs(self):
        month=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m")
        self.p.set_budget(month,1000,800)
        one=self.register();self.complete(self.p.claim())
        self.complete(self.p.claim(stages=["rights"]))
        a=self.p.claim(stages=["layout"])
        self.p.reserve_api(one,"layout",a["token"],"1"*64,700)
        two=self.register("c"*64);self.complete(self.p.claim(stages=["source"]))
        self.complete(self.p.claim(stages=["rights"]))
        b=self.p.claim(stages=["layout"])
        self.assertEqual(b["job"],two)
        with self.assertRaises(ValueError):self.p.reserve_api(two,"layout",b["token"],"2"*64,400)
        self.p.reserve_api(two,"layout",b["token"],"2"*64,300)
    def test_separate_connections_exclusive(self):
        self.register();other=Pipeline(self.root)
        try:
            self.p.claim()
            self.assertIsNone(other.claim())
        finally:other.close()

if __name__=="__main__":unittest.main()
