import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from reportlab.pdfgen.canvas import Canvas
from pipeline import Pipeline
from pipeline_intake import admit,do_source,do_rights,attach_rights,apply_rights_correction,encoded

def pdf(label):
    output=io.BytesIO()
    c=Canvas(output);c.drawString(50,600,label);c.showPage();c.save()
    return output.getvalue()

class Intake(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.p=Pipeline(Path(self.temp.name))
        self.raw=pdf("Original technical test, no music")
        self.sha=hashlib.sha256(self.raw).hexdigest()
        self.origin={"provider":"library","locator":"technical-fixture","version":"1"}
        self.profile="a"*64
    def tearDown(self):
        self.p.close();self.temp.cleanup()
    def proof(self,origin=None,sha=None):
        return self.p.put_artifact(encoded({"format":"ueben-source-access-1","source_sha":sha or self.sha,
            "origin":origin or self.origin,"authorized_source":True,"purpose":"private-rehearsal-preparation"}))
    def rights(self, *, render=True, remote=False, distribution=False):
        evidence=self.p.put_artifact(encoded({"format":"ueben-permission-evidence-1","source_sha":self.sha,
              "private_render_permission":render,"allow_remote_transcription":remote,"distribution_permission":distribution}))
        return self.p.put_artifact(encoded({"format":"ueben-rights-1","source_sha":self.sha,
              "private_render_permission":render,"allow_remote_transcription":remote,
              "distribution_permission":distribution,"permission_evidence_sha":evidence}))
    def register(self):
        return admit(self.p,self.raw,self.origin,self.proof(),self.profile)[0]
    def source(self):
        job=self.register();do_source(self.p,self.p.claim(stages=["source"]));return job
    def test_duplicate_bytes_do_not_reset(self):
        job=self.source()
        origin={"provider":"upload","locator":"second-original","version":"2"}
        self.assertEqual(admit(self.p,self.raw,origin,self.proof(origin),self.profile),(job,False))
        self.assertEqual(self.p.stage(job,"source")["state"],"done")
        self.assertEqual(self.p.db.execute("SELECT COUNT(*) FROM pipeline_intakes").fetchone()[0],2)
    def test_hash_and_origin_attestation(self):
        with self.assertRaises(ValueError):admit(self.p,pdf("Different bytes"),self.origin,self.proof(),self.profile)
        with self.assertRaises(ValueError):admit(self.p,self.raw,{**self.origin,"version":"2"},self.proof(),self.profile)
    def test_drive_filter_separate_from_permissions(self):
        origin={"provider":"drive","locator":"technical-drive-id","version":"1"}
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE drive_candidates(file_id TEXT,active INT,classification TEXT)")
        db.execute("INSERT INTO drive_candidates VALUES(?,0,'excluded')",(origin["locator"],))
        with self.assertRaises(ValueError):admit(self.p,self.raw,origin,self.proof(origin),self.profile,drive_db=db)
        db.execute("UPDATE drive_candidates SET active=1,classification='provisional eligible: owner match'")
        job,_=admit(self.p,self.raw,origin,self.proof(origin),self.profile,drive_db=db,published_refresh=True)
        do_source(self.p,self.p.claim(stages=["source"]))
        issue=do_rights(self.p,self.p.claim(stages=["rights"]))
        self.assertIsNotNone(issue)
        self.assertEqual(self.p.stage(job,"rights")["state"],"held")
        self.assertIsNone(self.p.claim(stages=["transcribe"]))
        db.close()
    def test_review_correction_revalidates_exact_rights(self):
        job=self.source()
        issue=do_rights(self.p,self.p.claim(stages=["rights"]))
        row=self.p.pending_reviews()[0]
        self.assertEqual(row["id"],issue)
        rights=self.rights(remote=True)
        correction=self.p.put_artifact(encoded({"format":"ueben-review-correction-1","issue_id":issue,
                 "input_sha":row["input_sha"],"evidence_sha":row["evidence_sha"],"artifact_sha":rights}))
        apply_rights_correction(self.p,issue,correction)
        self.assertEqual(self.p.stage(job,"rights")["state"],"pending")
        self.assertFalse(self.p.pending_reviews())
        self.assertIsNone(do_rights(self.p,self.p.claim(stages=["rights"])))
        self.assertEqual(self.p.stage(job,"rights")["state"],"done")
    def test_encrypted_reviewer_can_supply_missing_permission_evidence(self):
        from review_exchange import correction_packet,apply_correction,encrypt,decrypt
        from test_review_exchange import keypair
        job=self.source();issue=do_rights(self.p,self.p.claim(stages=["rights"]));row=self.p.pending_reviews()[0]
        evidence={"format":"ueben-permission-evidence-1","source_sha":self.sha,"private_render_permission":True,"allow_remote_transcription":False,"distribution_permission":False}
        h=hashlib.sha256(encoded(evidence)).hexdigest()
        decision={**evidence,"format":"ueben-rights-1","permission_evidence_sha":h}
        payload={"format":"ueben-rights-review-decision-1","decision":decision,"evidence":evidence}
        bad={**payload,"evidence":{**evidence,"distribution_permission":True}}
        private,public=keypair()
        def receive(value):
            packet=correction_packet(issue,row["evidence_sha"],row["input_sha"],encoded(value))
            return apply_correction(self.p,issue,decrypt(issue,"correction",encrypt(issue,"correction",packet,public),private))
        with self.assertRaises(ValueError):receive(bad)
        self.assertEqual(self.p.stage(job,"rights")["state"],"held")
        accepted=receive(payload);self.assertEqual(receive(payload),accepted);self.assertEqual(self.p.artifact(h).read_bytes(),encoded(evidence))
        do_rights(self.p,self.p.claim(stages=["rights"]))
        proof=json.loads(self.p.artifact(json.loads(self.p.stage(job,"rights")["receipt"])["artifact_sha"]).read_text())
        self.assertFalse(proof["distribution_permission"]);self.assertFalse(proof["allow_remote_transcription"])
    def test_permission_no_remote_no_paid_counts(self):
        job=self.source()
        attach_rights(self.p,job,self.rights(remote=False))
        self.assertIsNone(do_rights(self.p,self.p.claim(stages=["rights"])))
        claim=self.p.claim(stages=["layout"])
        with self.assertRaises(ValueError):self.p.api_preflight(job,"layout",claim["token"],"f"*64,self.sha)
    def test_invalid_pdf_container_blocks_source_completion(self):
        raw=b"%PDF-1.4\nnot a real PDF\n%%EOF";sha=hashlib.sha256(raw).hexdigest()
        job,_=admit(self.p,raw,self.origin,self.proof(sha=sha),self.profile)
        issue=do_source(self.p,self.p.claim(stages=["source"]))
        self.assertIsNotNone(issue)
        self.assertEqual(self.p.stage(job,"source")["state"],"held")

if __name__=="__main__":unittest.main()
