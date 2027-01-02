import copy
from io import BytesIO
import unittest
from PIL import Image
from gpt_notation import SOL,ASTRA,InvalidDraft,sha
from gpt_real_benchmark import norm
from localized_review import reviewed_bands,make_local,merge_local
from test_gpt_real_benchmark import spec,fixture

class Localization(unittest.TestCase):
    def setUp(self):
        buf=BytesIO();Image.new("RGB",(800,400),"white").save(buf,format="PNG")
        self.raw=buf.getvalue();self.parent={**spec(),"crop_sha256":sha(self.raw)}
        self.bands=reviewed_bands(self.parent,{"S":[1000,4000],"T":[5500,9000]},
                                  {"S":[1020,4010],"T":[5520,9010]})
    def region(self,lane):
        local=make_local(self.parent,self.raw,self.bands,lane,[1]);s=local["spec"]
        source=fixture();source["bars"][0]["lanes"]=[l for l in source["bars"][0]["lanes"] if l["lane"]==lane]
        return {"parent_crop_sha":local["parent_crop_sha"],"spec":s,
                "passes":[{"pass_id":m,"model":m,"raw":source,"normalized":norm(s,source),"valid":True} for m in (SOL,ASTRA)]}
    def test_staff_width_and_exact_scope(self):
        r=make_local(self.parent,self.raw,self.bands,"S",[1])
        with Image.open(BytesIO(r["image"])) as im:self.assertEqual(im.width,800)
        self.assertEqual(r["spec"]["lanes"],["S"])
        self.assertEqual(r["spec"]["crop_sha256"],sha(r["image"]))
        with self.assertRaises(InvalidDraft):make_local(self.parent,b"changed",self.bands,"S",[1])
        with self.assertRaises(InvalidDraft):make_local(self.parent,self.raw,self.bands,"S",[2])
    def test_disagreeing_geometry_holds(self):
        with self.assertRaises(InvalidDraft):reviewed_bands(self.parent,{"S":[1000,4000],"T":[5500,9000]},
            {"S":[1500,4100],"T":[5500,9000]})
    def test_merge_requires_every_lane_and_independent_agreement(self):
        a,b=self.region("S"),self.region("T")
        self.assertEqual(merge_local(self.parent,self.raw,self.bands,[a,b]),norm(self.parent,fixture()))
        with self.assertRaises(InvalidDraft):merge_local(self.parent,self.raw,self.bands,[a])
        c=copy.deepcopy(a);c["passes"]=c["passes"][:1]
        with self.assertRaises(InvalidDraft):merge_local(self.parent,self.raw,self.bands,[c,b])
        c=copy.deepcopy(a);c["spec"]["crop_sha256"]="f"*64
        with self.assertRaises(InvalidDraft):merge_local(self.parent,self.raw,self.bands,[c,b])
        c=copy.deepcopy(a);c["passes"][1]["pass_id"]=c["passes"][0]["pass_id"]
        with self.assertRaises(InvalidDraft):merge_local(self.parent,self.raw,self.bands,[c,b])
        c=copy.deepcopy(a);c["parent_crop_sha"]="f"*64
        with self.assertRaises(InvalidDraft):merge_local(self.parent,self.raw,self.bands,[c,b])
if __name__=="__main__":unittest.main()
