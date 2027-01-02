from copy import deepcopy
from decimal import Decimal
import re
import json
import unittest

from gpt_notation import ASTRA, SOL, InvalidDraft, route_chunk, sha, validate_draft, DRAFT_SCHEMA, PROMPT
from gpt_provider import OpenAIProvider, ProviderError

CROP=b"\x89PNG\r\n\x1a\noriginal synthetic fixture placeholder"
SPEC={"format":"ueben-transcription-chunk-1","source_sha256":"a"*64,"crop_sha256":sha(CROP),
      "page":1,"bars":[{"bar":1,"quarters_numerator":4,"quarters_denominator":1}],
      "lanes":["S","A"],"source_reviewed_for_transcription":True,"render_permission_confirmed":True}
def note(p):
    return {"kind":"note","pitch":p,"quarters_numerator":4,"quarters_denominator":1,
            "lyric":"la","syllabic":"single","tie_start":False,"tie_stop":False,"uncertain":False}
def draft(p="C5"):
    return {"bars":[{"bar":1,"lanes":[{"lane":"S","events":[note(p)]},{"lane":"A","events":[note("E4")]}]}],"issues":[]}

class TestRouting(unittest.TestCase):
    def route(self, responses, **kwargs):
        models=[]
        it=iter(responses)
        def mock(model,prompt,spec,crop,schema):
            models.append(model)
            self.assertEqual(crop,CROP)
            self.assertEqual(schema,DRAFT_SCHEMA)
            return deepcopy(next(it))
        return route_chunk(SPEC,CROP,mock,**kwargs),models

    def test_solved_by_sol(self):
        r,models=self.route([draft(),draft()])
        self.assertEqual(models,[SOL,SOL])
        self.assertEqual(r["status"],"needs_review")
        self.assertFalse(r["score_verified"])
        self.assertTrue(r["review_required"])

    def test_disagree_escalate(self):
        r,models=self.route([draft(),draft("D5"),draft("D5"),draft("D5")])
        self.assertEqual(models,[SOL,SOL,ASTRA,ASTRA])
        self.assertEqual(r["status"],"needs_review")
        self.assertEqual(r["draft"]["bars"][0]["lanes"][0]["events"][0]["pitch"],"D5")

    def test_wrong_duration_escalates(self):
        wrong=draft()
        wrong["bars"][0]["lanes"][0]["events"][0]["quarters_numerator"]=3
        r,models=self.route([wrong,draft(),draft()])
        self.assertEqual(models,[SOL,ASTRA,ASTRA])
        self.assertEqual(r["status"],"needs_review")

    def test_disagree_at_astra_blocks(self):
        r,models=self.route([draft(),draft("D5"),draft(),draft("D5")])
        self.assertEqual(models,[SOL,SOL,ASTRA,ASTRA])
        self.assertEqual(r["status"],"blocked")
        self.assertIsNone(r["draft"])

    def test_uncertainty_never_accepted(self):
        wrong=draft()
        wrong["bars"][0]["lanes"][0]["events"][0]["uncertain"]=True
        r,models=self.route([wrong,wrong])
        self.assertEqual(models,[SOL,ASTRA])
        self.assertEqual(r["status"],"blocked")

    def test_no_astra_option(self):
        r,models=self.route([draft(),draft("D5")],allow_astra=False)
        self.assertEqual(models,[SOL,SOL])
        self.assertEqual(r["status"],"blocked")

    def test_corrupted_crop_and_permission_block_before_provider(self):
        def no(*a): self.fail("Provider should not be called")
        with self.assertRaises(InvalidDraft):
            route_chunk(SPEC,b"tampered",no)
        with self.assertRaises(InvalidDraft):
            route_chunk({**SPEC,"render_permission_confirmed":False},CROP,no)

    def test_missing_lane_and_duplicate_lane(self):
        for lanes in ([{"lane":"S","events":[note("C5")]}],
                      [{"lane":"S","events":[note("C5")]},{"lane":"S","events":[note("D5")]}]):
            wrong=draft()
            wrong["bars"][0]["lanes"]=lanes
            with self.assertRaises(InvalidDraft):
                validate_draft(SPEC,wrong)

    def test_scientific_pitch_schema_and_validator(self):
        pattern=DRAFT_SCHEMA["properties"]["bars"]["items"]["properties"]["lanes"]["items"]["properties"]["events"]["items"]["properties"]["pitch"]["anyOf"][0]["pattern"]
        for p in ("C4","F#5","Bb3","G##4","Abb3"):
            self.assertIsNotNone(re.fullmatch(pattern,p))
            self.assertEqual(validate_draft(SPEC,draft(p))["bars"][0]["lanes"][0]["events"][0]["pitch"],p)
        for p in ("F♯5","C","c4","MIDI60","H4","C9"):
            self.assertIsNone(re.fullmatch(pattern,p))
            with self.assertRaises(InvalidDraft):
                validate_draft(SPEC,draft(p))

    def test_cross_bar_tie_check(self):
        spec=deepcopy(SPEC); spec["bars"].append({"bar":2,"quarters_numerator":4,"quarters_denominator":1})
        d=draft(); first=d["bars"][0]["lanes"][0]["events"][0]; first["tie_start"]=True
        d["bars"].append({"bar":2,"lanes":[{"lane":"S","events":[{**note("D5"),"tie_stop":True}]},{"lane":"A","events":[note("E4")]}]})
        with self.assertRaises(InvalidDraft):
            validate_draft(spec,d)
        d["bars"][1]["lanes"][0]["events"][0]["pitch"]="C5"
        self.assertFalse(validate_draft(spec,d)["tie_out"]["S"])

class TestProvider(unittest.TestCase):
    def test_opt_in_required(self):
        with self.assertRaises(ProviderError):
            OpenAIProvider(allow_remote=False,budget_usd=1,max_calls=4)

    def test_budget_blocks_before_generation(self):
        paths=[]
        def mock(path,body):
            paths.append(path)
            return {"input_tokens":12000}
        p=OpenAIProvider(allow_remote=True,budget_usd="0.001",max_calls=4,request=mock)
        with self.assertRaises(ProviderError):
            p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA)
        self.assertEqual(paths,["/input_tokens"])
        self.assertEqual(p.calls,0)

    def test_store_disabled_and_usage_accounting(self):
        paths=[]
        def mock(path,body):
            paths.append(path)
            if path=="/input_tokens": return {"input_tokens":1000}
            self.assertIs(body["store"],False)
            self.assertEqual(body["service_tier"],"default")
            self.assertEqual(body["max_output_tokens"],1024)
            self.assertEqual(body["text"]["format"]["strict"],True)
            return {"status":"completed","usage":{"input_tokens":1000,"output_tokens":500},
                     "output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(draft())}]}]}
        p=OpenAIProvider(allow_remote=True,budget_usd=1,max_calls=1,max_output_tokens=1024,request=mock)
        self.assertEqual(p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA),draft())
        self.assertEqual(p.reserved,Decimal("0.007"))
        with self.assertRaises(ProviderError):
            p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA)
        self.assertEqual(paths,["/input_tokens",""])

    def test_incomplete_response_blocks_and_keeps_cost(self):
        def mock(path,body):
            if path=="/input_tokens": return {"input_tokens":1000}
            return {"status":"incomplete","usage":{"input_tokens":1000,"output_tokens":1024},"output":[]}
        p=OpenAIProvider(allow_remote=True,budget_usd=1,max_calls=1,max_output_tokens=1024,request=mock)
        with self.assertRaises(ProviderError):
            p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA)
        self.assertEqual(p.reserved,Decimal("0.01224"))

    def test_failed_transport_retains_worst_case(self):
        def mock(path,body):
            if path=="/input_tokens": return {"input_tokens":1000}
            raise ProviderError("Ambiguous transport")
        p=OpenAIProvider(allow_remote=True,budget_usd=1,max_calls=1,max_output_tokens=1024,request=mock)
        with self.assertRaises(ProviderError):
            p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA)
        self.assertEqual(p.reserved,Decimal("0.01224"))
        self.assertEqual(p.calls,1)

if __name__=="__main__":
    unittest.main()


class TestDurableCheckpoint(unittest.TestCase):
    def test_completed_first_pass_is_retained_if_next_request_fails(self):
        events=[]
        def mock(*args):
            if events:raise ProviderError("Ambiguous transport")
            return draft()
        with self.assertRaises(ProviderError):
            route_chunk(SPEC,CROP,mock,checkpoint=events.append)
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]["sequence"],1)
        self.assertEqual(events[0]["crop_sha256"],SPEC["crop_sha256"])
        self.assertTrue(events[0]["structural_ok"])
        self.assertEqual(events[0]["normalized"],validate_draft(SPEC,draft()))

    def test_reservation_survives_ambiguous_request_in_private_journal(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            journal=Path(d)/'journal'
            def mock(path,body):
                if path=="/input_tokens":return {"input_tokens":1000}
                # Reservation must already be on disk before the paid call.
                event=json.loads((journal/'0001-reserved.json').read_text())
                self.assertEqual(event["request_worst_case_usd"],"0.01224")
                self.assertEqual(event["crop_sha256"],SPEC["crop_sha256"])
                raise ProviderError("Ambiguous transport")
            p=OpenAIProvider(allow_remote=True,budget_usd=1,max_calls=1,max_output_tokens=1024,request=mock)
            p.start_journal(journal)
            with self.assertRaises(ProviderError):p(SOL,PROMPT,SPEC,CROP,DRAFT_SCHEMA)
            self.assertTrue((journal/'0001-reserved.json').exists())
            self.assertFalse((journal/'0001-usage.json').exists())
            self.assertEqual(p.reserved,Decimal("0.01224"))
            with self.assertRaises(ProviderError):p.start_journal(Path(d)/'new')
