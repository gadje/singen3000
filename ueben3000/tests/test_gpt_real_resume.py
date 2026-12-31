import copy
import unittest
from gpt_notation import SOL, ASTRA, InvalidDraft
from gpt_real_benchmark import norm
from gpt_real_resume import merge
from test_gpt_real_benchmark import spec, fixture

def result(passes, cost="0.05"):
    return {"format":"ueben-real-benchmark-1","source_sha256":"a"*64,"scope":{"bar_count":1},
            "chunks":[{"spec":spec(),"passes":passes,"agreed":None}],"stop":None,"score_verified":False,
            "usage":{"calls":len(passes),"estimated_or_reserved_usd":cost,"requests":[]}}

def reading(model, raw=None):
    raw=raw or fixture()
    return {"model":model,"raw":raw,"normalized":norm(spec(),raw),"valid":True}

class Resume(unittest.TestCase):
    def test_merge_independent_cross_model(self):
        a,b=result([reading(SOL)]),result([reading(ASTRA)])
        c=merge(a,b)
        self.assertEqual(c["chunks"][0]["agreed"],norm(spec(),fixture()))
        self.assertEqual(c["usage"]["estimated_or_reserved_usd"],"0.10")
        self.assertFalse(c["score_verified"])
    def test_reject_crop_mismatch(self):
        a,b=result([reading(SOL)]),result([reading(ASTRA)])
        b["chunks"][0]["spec"]["crop_sha256"]="c"*64
        with self.assertRaises(InvalidDraft):merge(a,b)
    def test_reject_tampered_pass(self):
        a,b=result([reading(SOL)]),result([reading(ASTRA)])
        b["chunks"][0]["passes"][0]["normalized"]=None
        with self.assertRaises(InvalidDraft):merge(a,b)
    def test_conflict_remains_unresolved(self):
        raw=fixture();raw["bars"][0]["lanes"][1]["events"][0]["p"]=["D5"]
        a,b=result([reading(SOL)]),result([reading(ASTRA,raw)])
        self.assertIsNone(merge(a,b)["chunks"][0]["agreed"])
    def test_reject_excess_same_model_passes(self):
        a,b=result([reading(SOL),reading(SOL)]),result([reading(SOL)])
        with self.assertRaises(InvalidDraft):merge(a,b)
