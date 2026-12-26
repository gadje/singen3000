from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from gpt_layout import propose, read_page, validate_page_spec
from gpt_notation import SOL, ASTRA, InvalidDraft, sha
from gpt_score import digest, read_json, validate_manifest, write_json

def value(bbox=None):
    return {"systems":[{"bbox":bbox or [400,1000,9700,8500],"bars":[
        {"beats":4,"beat_type":4,"quarters_numerator":4,"quarters_denominator":1,"printed_bar":1},
        {"beats":4,"beat_type":4,"quarters_numerator":4,"quarters_denominator":1,"printed_bar":None}
    ]}],"issues":[]}

CROP=b"\x89PNG\r\n\x1a\noriginal layout fixture placeholder"
SPEC={"format":"ueben-layout-page-1","source_sha256":"a"*64,"crop_sha256":sha(CROP),"page":1,
      "lanes":["S","A"],"previous_meter":None,"render_permission_confirmed":True}

class TestLayout(unittest.TestCase):
    def test_consensus_expands_near_agreeing_boxes(self):
        items=iter([value(),value([420,1010,9680,8510])]); calls=[]
        def mock(model,*args): calls.append(model); return next(items)
        r=read_page(SPEC,CROP,mock)
        self.assertEqual(calls,[SOL,SOL])
        self.assertEqual(r["status"],"draft")
        self.assertEqual(r["systems"][0]["bbox"],[300,900,9800,8610])

    def test_meter_disagreement_escalates(self):
        bad=value(); bad["systems"][0]["bars"][0].update(beats=3,quarters_numerator=3)
        items=iter([value(),bad,value(),value()]); calls=[]
        def mock(model,*args): calls.append(model); return next(items)
        self.assertEqual(read_page(SPEC,CROP,mock)["status"],"draft")
        self.assertEqual(calls,[SOL,SOL,ASTRA,ASTRA])

    def test_ambiguous_layout_blocks(self):
        bad=value([3100,500,7000,4000])
        items=iter([value(),bad,value(),bad])
        self.assertEqual(read_page(SPEC,CROP,lambda *a:next(items))["status"],"blocked")

    def test_permission_and_integrity(self):
        def no(*a): self.fail("Provider should not be called")
        with self.assertRaises(InvalidDraft): read_page(SPEC,b"tampered",no)
        with self.assertRaises(InvalidDraft): read_page({**SPEC,"render_permission_confirmed":False},CROP,no)

    def test_pdf_proposal_is_not_preparation_approval(self):
        from reportlab.pdfgen import canvas
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); source=root/"source.pdf"
            c=canvas.Canvas(str(source),pagesize=(400,300))
            c.drawString(40,220,"Original synthetic scope; two bar geometry test"); c.showPage(); c.save()
            scope={"format":"ueben-layout-scope-1","source_sha256":digest(source),"render_permission_confirmed":True,
                   "title":"Synthetic scope","composer":"Original fixture","bpm":100,
                   "lanes":[{"lane":"S","part":"S","label":"S","written_to_sounding_octaves":0}],
                   "ignored_source_lanes":[],"first_bar":1}
            write_json(root/"scope.json",scope)
            self.assertTrue(propose(source,root/"scope.json",root/"proposal",lambda *a:value()))
            m=read_json(root/"proposal"/"manifest-proposal.json")
            self.assertEqual(m["chunks"][0]["bars"],[1,2])
            self.assertFalse(m["source_scope_complete"])
            self.assertFalse(m["source_reviewed_for_transcription"])
            with self.assertRaises(InvalidDraft): validate_manifest(m)
            m.update(source_scope_complete=True,source_reviewed_for_transcription=True,marks=[[1,.8],[3,.8]])
            self.assertEqual(validate_manifest(m),m)

if __name__=="__main__":
    unittest.main()
