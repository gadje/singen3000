"""Exercise the actual provider entry point with a private ledger and no network."""
import datetime
import json
from pathlib import Path
import tempfile
import unittest
from gpt_provider import OpenAIProvider, ProviderError
from pipeline import Pipeline, GATES
from test_gpt_transcription import SOL, PROMPT, SPEC, CROP, DRAFT_SCHEMA, draft

class IntegratedProvider(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.p=Pipeline(self.root)
        self.job=self.p.register(SPEC["source_sha256"],"b"*64)[0]
        for stage in ("source","rights","layout"):
            c=self.p.claim(stages=[stage])
            data=stage.encode() if stage!="rights" else json.dumps({"format":"ueben-rights-1","source_sha":SPEC["source_sha256"],"private_render_permission":True,"allow_remote_transcription":True}).encode()
            self.p.complete(c["job"],stage,c["token"],{"job":c["job"],"stage":stage,"input_sha":c["input_sha"],
                "artifact_sha":self.p.put_artifact(data),"checks":{x:True for x in GATES[stage]}})
        self.claim=self.p.claim(stages=["transcribe"])
        self.month=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m")
        self.paths=[]
    def tearDown(self):
        self.p.close();self.temp.cleanup()
    def provider(self,mock, name):
        p=OpenAIProvider(allow_remote=True,budget_usd=1,max_calls=10,max_output_tokens=1024,request=mock)
        p.bind_pipeline(self.p,self.claim);p.start_journal(self.root/name);return p
    def test_explicit_budget_before_dispatch(self):
        def mock(path,body):
            self.paths.append(path)
            if path=="/input_tokens":return {"input_tokens":1000}
            row=self.p.db.execute("SELECT maximum_micros FROM api_reservation").fetchone()
            self.assertEqual(row[0],12240)
            return {"status":"completed","usage":{"input_tokens":1000,"output_tokens":500},
                    "output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(draft())}]}]}
        p=self.provider(mock,"journal1")
        p.begin_pass("first:1")
        with self.assertRaises(ProviderError):p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA)
        self.assertEqual(self.paths,[])
        self.p.set_budget(self.month,1_000_000,20_000)
        p.begin_pass("first:1")
        self.assertEqual(p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA),draft())
        row=self.p.db.execute("SELECT * FROM api_reservation").fetchone()
        self.assertEqual(row["actual_micros"],7000)
        self.assertEqual(json.loads(self.p.artifact(row["response_sha"]).read_text())["status"],"completed")
        p.begin_pass("first:1")
        with self.assertRaises(ProviderError):p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA)
        self.assertEqual(self.paths,["/input_tokens",""])
    def test_ambiguous_generation_not_replayed_on_reopen(self):
        def mock(path,body):
            self.paths.append(path)
            if path=="/input_tokens":return {"input_tokens":1000}
            raise ProviderError("Ambiguous transport")
        self.p.set_budget(self.month,1_000_000,20_000)
        p=self.provider(mock,"journal1");p.begin_pass("first:1")
        with self.assertRaises(ProviderError):p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA)
        row=self.p.db.execute("SELECT * FROM api_reservation").fetchone()
        self.assertIsNone(row["actual_micros"]);self.assertEqual(row["maximum_micros"],12240)
        self.p.close();self.p=Pipeline(self.root)
        p=self.provider(mock,"journal2");p.begin_pass("first:1")
        with self.assertRaises(ProviderError):p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA)
        self.assertEqual(self.paths,["/input_tokens",""])
    def test_settled_response_recovers_without_counter_or_dispatch(self):
        def mock(path,body):
            self.paths.append(path)
            if path=="/input_tokens":return {"input_tokens":1000}
            return {"status":"completed","usage":{"input_tokens":1000,"output_tokens":500},"output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(draft())}]}]}
        self.p.set_budget(self.month,1_000_000,20_000)
        p=self.provider(mock,"journal1");p.begin_pass("first:1");self.assertEqual(p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA),draft())
        self.p.close();self.p=Pipeline(self.root)
        p=self.provider(mock,"journal2");self.assertEqual(p.recover_pass(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA,"first:1"),draft());self.assertIsNone(p.recover_pass(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA,"first:2"));self.assertEqual(self.paths,["/input_tokens",""])
    def test_missing_pass_or_wrong_source_blocks_before_remote(self):
        def mock(path,body):self.fail("Unexpected remote request")
        self.p.set_budget(self.month,1_000_000,20_000)
        p=self.provider(mock,"journal1")
        with self.assertRaises(ProviderError):p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA)
        p.begin_pass("first:1")
        spec={**SPEC,"source_sha256":"c"*64}
        with self.assertRaises(ProviderError):p(SOL,PROMPT,spec,CROP,DRAFT_SCHEMA)

if __name__=="__main__":unittest.main()
