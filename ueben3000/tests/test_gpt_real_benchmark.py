import copy
from fractions import Fraction
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from gpt_notation import SOL, ASTRA, InvalidDraft
from gpt_real_benchmark import norm, agree, midi, compare, run, full_tie_consensus

def note(pitches,n=1,d=1,ts=(),te=(),lyric="la"):
    return {"p":pitches,"n":n,"d":d,"l":lyric,"sy":"single" if lyric else None,
            "ts":list(ts),"te":list(te),"u":False}

def spec():
    return {"format":"ueben-transcription-chunk-1","source_sha256":"a"*64,"crop_sha256":"b"*64,
        "page":1,"bars":[{"bar":1,"quarters_numerator":2,"quarters_denominator":1}],
        "lanes":["S","T"],"source_reviewed_for_transcription":True,"render_permission_confirmed":True}

def fixture():
    return {"bars":[{"bar":1,"lanes":[{"lane":"S","events":[
        note(["G4","E4"],ts=["G4"]),note(["G4","F4"],te=["G4"],lyric=None)]},
        {"lane":"T","events":[note(["C5"],2)]}]}],"issues":[]}

class TestRealBenchmark(unittest.TestCase):
    def test_chord_partial_tie_and_octave(self):
        val=norm(spec(),fixture())
        self.assertEqual(val["bars"][0]["lanes"][0]["events"][0]["p"],["E4","G4"])
        self.assertEqual(midi("C5",-1),60)
        self.assertEqual(midi("Bb4",0),70)
    def test_invalid_fails_closed(self):
        for mutation in (
            lambda v:v["issues"].append({"bar":1,"lane":"S","detail":"unclear"}),
            lambda v:v["bars"][0]["lanes"][0]["events"][1].update(te=[]),
            lambda v:v["bars"][0]["lanes"][0]["events"][0].update(n=2),
            lambda v:v["bars"][0]["lanes"][0]["events"][0].update(u=True),
            lambda v:v["bars"][0]["lanes"][0]["events"][0].update(p=["E","G4"]),
        ):
            v=fixture();mutation(v)
            with self.assertRaises(InvalidDraft):norm(spec(),v)
    def test_agreement_requires_two_valid_same_model(self):
        v=norm(spec(),fixture())
        p={"model":SOL,"valid":True,"normalized":v}
        self.assertIsNone(agree([p],SOL))
        self.assertEqual(agree([p,p],SOL),v)
        self.assertIsNone(agree([p,{**p,"model":ASTRA}],SOL))
        wrong=copy.deepcopy(v);wrong["bars"][0]["lanes"][0]["events"][0]["p"]=["E4","G#4"]
        self.assertIsNone(agree([p,{**p,"normalized":wrong}],SOL))
    def test_full_tie_consensus_checks_chunk_boundaries(self):
        v=norm(spec(),fixture())
        self.assertTrue(full_tie_consensus([{"agreed":v}]))
        self.assertFalse(full_tie_consensus([{"agreed":None}]))
        broken=copy.deepcopy(v)
        broken["bars"][0]["lanes"][0]["events"][-1]["ts"]=["F4"]
        self.assertFalse(full_tie_consensus([{"agreed":broken}]))
    def test_full_first_pass_before_verification(self):
        class Mock:
            calls=0
            reserved=0
            usage=[]
            seen=[]
            def __call__(self,model,prompt,scope,crop,schema):
                self.calls+=1
                self.seen.append((scope["page"],model))
                raw=fixture();raw["bars"][0]["bar"]=scope["bars"][0]["bar"]
                return raw
        with TemporaryDirectory() as d:
            base=Path(d);crop=base/"crop.png";crop.write_bytes(b"mock")
            s1=spec();s2=copy.deepcopy(s1);s2["page"]=2;s2["bars"][0]["bar"]=2
            scope={"source_sha256":"a"*64,"bar_count":2}
            provider=Mock()
            with patch("gpt_real_benchmark.scope_entries",return_value=[(1,s1,crop),(2,s2,crop)]):
                run(base/"unused.pdf",scope,base/"run",provider)
            self.assertEqual(provider.seen,[(1,SOL),(2,SOL),(1,SOL),(2,SOL)])
            self.assertTrue((base/"run"/"result.json").is_file())
    def test_explicit_delta_only_reads_planned_chunks(self):
        class Mock:
            calls=0
            reserved=0
            usage=[]
            seen=[]
            def __call__(self,model,prompt,scope,crop,schema):
                self.calls+=1
                self.seen.append((scope["page"],model))
                raw=fixture();raw["bars"][0]["bar"]=scope["bars"][0]["bar"]
                return raw
        with TemporaryDirectory() as d:
            base=Path(d);crop=base/"crop.png";crop.write_bytes(b"mock")
            s1=spec();s2=copy.deepcopy(s1);s2["page"]=2;s2["bars"][0]["bar"]=2
            scope={"source_sha256":"a"*64,"bar_count":2}
            provider=Mock()
            with patch("gpt_real_benchmark.scope_entries",return_value=[(1,s1,crop),(2,s2,crop)]):
                run(base/"unused.pdf",scope,base/"run",provider,[(2,ASTRA)])
            self.assertEqual(provider.seen,[(2,ASTRA)])
            self.assertEqual(len(list((base/"run"/"private-passes").glob("*.json"))),1)

    def test_comparison_merges_only_tied_pitch(self):
        v=fixture()
        res={"scope":{"quarters_per_bar":[2,1],"lanes":{"S":0,"T":-1}},
            "chunks":[{"spec":spec(),"passes":[{"raw":v}],"agreed":norm(spec(),v)}]}
        reference={"format":"ueben-player-reference-1","units_per_quarter":12,"voice_order":["S","T"],
            "music":[[0,12,0,[64]],[0,24,0,[67]],[12,12,0,[65]],[0,24,1,[60]]]}
        m=compare(res,reference)
        self.assertEqual(m["first"]["pitch_onset_duration"]["recall"],1.0)
        self.assertEqual(m["agreed"]["pitch_onset_duration"]["precision"],1.0)
        self.assertEqual(m["first"]["covered_bar_exact"]["f1"],1.0)
        self.assertEqual(m["first"]["by_voice"]["T"]["matched"],1)
        self.assertEqual(m["first"]["by_system"][0]["exact"]["matched"],4)
        res["chunks"][0]["agreed"]=None
        m=compare(res,reference)
        self.assertEqual(m["agreed"]["pitch_onset_duration"]["recall"],0.0)
        self.assertIsNone(m["agreed"]["covered_bar_exact"]["recall"])

if __name__=="__main__":
    unittest.main()
