"""Original fixture and offline mock; no API call or published content."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from gpt_notation import ASTRA, SOL, InvalidDraft, content_hash
from gpt_score import (assemble,digest,load_prepared,prepare,read_json,transcribe,
                       validate_manifest,write_json)
from score_xml import score

def fixture(path):
    from reportlab.pdfgen import canvas
    c=canvas.Canvas(str(path),pagesize=(400,400))
    c.setFont("Helvetica",10)
    c.drawString(20,380,"Original technical exercise")
    for i,base in enumerate((320,250,180,110)):
        c.drawString(12,base+6,("S","A","T","B")[i])
        for line in range(5): c.line(32,base+4*line,368,base+4*line)
        for x in (185,368): c.line(x,base,x,base+16)
        # Whole-note shapes; original synthetic fixture only.
        for j,x in enumerate((92,270)):
            y=base+(12,6,8,2)[i]+(0 if i==0 else j*2)
            c.ellipse(x-4,y-2.5,x+4,y+2.5)
            if i==0: c.drawString(x-3,base-17,"la" if j==0 else "")
            else: c.drawString(x-3,base-17,"na")
        if i==0: c.arc(92,base-8,270,base+4,0,180)
    c.showPage(); c.save()

def manifest(source):
    return {"format":"ueben-gpt-score-1","source_sha256":digest(source),
      "source_reviewed_for_transcription":True,"render_permission_confirmed":True,
      "source_scope_complete":True,"title":"Original technical exercise","composer":"Synthetic",
      "bpm":100,"lanes":[{"lane":p,"part":p,"label":p,"written_to_sounding_octaves":-1 if p=="T" else 0} for p in "SATB"],
      "ignored_source_lanes":[],
      "bars":[{"bar":i,"beats":4,"beat_type":4,"quarters_numerator":4,"quarters_denominator":1} for i in (1,2)],
      "chunks":[{"page":1,"bbox":[500,1000,4900,8000],"bars":[1]},
                {"page":1,"bbox":[4500,1000,9500,8000],"bars":[2]}],
      "marks":[[1,0.8],[3,0.8]]}

def note(pitch,lyric,tie_start=False,tie_stop=False):
    return {"kind":"note","pitch":pitch,"quarters_numerator":4,"quarters_denominator":1,
            "lyric":lyric,"syllabic":"single" if lyric else None,
            "tie_start":tie_start,"tie_stop":tie_stop,"uncertain":False}

def candidate(spec,*,wrong_tie=False):
    bars=[]
    for b in spec["bars"]:
        i=b["bar"]
        notes=[note("C5" if not wrong_tie or i==1 else "D5","la" if i==1 else None,i==1,i==2),
               note("E4" if i==1 else "F4","na"),
               note("G4" if i==1 else "A4","na"),
               note("C3" if i==1 else "D3","na")]
        bars.append({"bar":i,"lanes":[{"lane":p,"events":[n]} for p,n in zip("SATB",notes)]})
    return {"bars":bars,"issues":[]}

class TestScore(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name); self.pdf=self.root/"input.pdf"; fixture(self.pdf)
        self.m=manifest(self.pdf)
        self.manifest=self.root/"m.json"; write_json(self.manifest,self.m)
        self.prepared=self.root/"prepared"; self.run=self.root/"run"; self.output=self.root/"out"

    def tearDown(self):
        self.temp.cleanup()

    def source_prepare(self):
        prepare(self.pdf,self.manifest,self.prepared)
        m,ch=load_prepared(self.prepared)
        self.assertEqual(m,self.m); self.assertEqual(len(ch),2)
        self.assertNotEqual(ch[0]["spec"]["crop_sha256"],ch[1]["spec"]["crop_sha256"])

    def test_pdf_to_xml_and_existing_score_parser(self):
        self.source_prepare()
        models=[]
        def mock(model,prompt,spec,crop,schema):
            models.append(model)
            self.assertTrue(crop.startswith(b"\x89PNG\r\n\x1a\n"))
            return candidate(spec)
        self.assertTrue(transcribe(self.prepared,self.run,mock))
        self.assertEqual(models,[SOL,SOL,SOL,SOL])
        receipt=assemble(self.prepared,self.run,self.output)
        self.assertTrue(receipt["review_required"])
        self.assertFalse(receipt["score_verified"])
        self.assertFalse(receipt["render_permission_confirmed"])
        self.assertEqual((receipt["parts"],receipt["bars"]),(4,2))
        parsed=score(self.output/"draft.musicxml",read_json(self.output/"mapping.json"))
        self.assertEqual(parsed["bar_starts_q"],["0","4","8"])
        by_part={p["part"]:p for p in parsed["parts"]}
        self.assertEqual(by_part["S"]["notes"][0]["q_duration"],"8")
        self.assertEqual(by_part["S"]["notes"][0]["midi"],72)
        self.assertEqual(by_part["T"]["notes"][0]["midi"],55)
        self.assertEqual(by_part["A"]["notes"][1]["midi"],65)

    def test_cross_chunk_tie_blocks(self):
        self.source_prepare()
        self.assertTrue(transcribe(self.prepared,self.run,lambda model,prompt,spec,crop,schema: candidate(spec,wrong_tie=True)))
        with self.assertRaisesRegex(InvalidDraft,"Tie disagrees"):
            assemble(self.prepared,self.run,self.output)
        self.assertFalse(self.output.exists())

    def test_facilitated_astra_escalation(self):
        self.source_prepare()
        models=[]
        def mock(model,prompt,spec,crop,schema):
            models.append(model)
            r=candidate(spec)
            if model==SOL and spec["bars"][0]["bar"]==1:
                r["issues"]=[{"bar":1,"lane":"S","detail":"synthetic uncertainty"}]
            return r
        self.assertTrue(transcribe(self.prepared,self.run,mock))
        self.assertEqual(models,[SOL,ASTRA,ASTRA,SOL,SOL])
        self.assertEqual(assemble(self.prepared,self.run,self.output)["bars"],2)

    def test_blocked_chunk_stops_before_next(self):
        self.source_prepare()
        calls=[]
        def mock(model,prompt,spec,crop,schema):
            calls.append(model)
            r=candidate(spec); r["issues"]=[{"bar":1,"lane":None,"detail":"synthetic uncertainty"}]
            return r
        self.assertFalse(transcribe(self.prepared,self.run,mock))
        self.assertEqual(calls,[SOL,ASTRA])
        self.assertFalse((self.run/"0002.json").exists())
        with self.assertRaises(InvalidDraft):
            assemble(self.prepared,self.run,self.output)

    def test_changed_crop_refused_before_model(self):
        self.source_prepare()
        p=self.prepared/"crops"/"0001.png"; p.write_bytes(p.read_bytes()+b"x")
        def no(*a): self.fail("Never call provider for changed source")
        with self.assertRaisesRegex(InvalidDraft,"integrity"):
            transcribe(self.prepared,self.run,no)

    def test_changed_source_refused_before_model(self):
        self.source_prepare()
        p=self.prepared/"source.pdf"; p.write_bytes(p.read_bytes()+b"x")
        def no(*a): self.fail("Never call provider for changed source")
        with self.assertRaisesRegex(InvalidDraft,"digest"):
            transcribe(self.prepared,self.run,no)

    def test_gaps_duplicates_rights_and_bar_lengths(self):
        for change in (
            lambda m: m["chunks"][1].update(bars=[1]),
            lambda m: m["chunks"][0].update(bars=[2]),
            lambda m: m.update(render_permission_confirmed=False),
            lambda m: m.update(bars=[{**m["bars"][0],"quarters_numerator":5},m["bars"][1]]),
            lambda m: m["lanes"][1].update(part="S"),
        ):
            m=deepcopy(self.m); change(m)
            with self.assertRaises(InvalidDraft): validate_manifest(m)

    def test_receipt_digest_prevents_accidental_edit(self):
        self.source_prepare()
        self.assertTrue(transcribe(self.prepared,self.run,lambda model,prompt,spec,crop,schema: candidate(spec)))
        receipt_path=self.run/"0001.json"
        r=read_json(receipt_path)
        r["draft"]["bars"][0]["lanes"][1]["events"][0]["pitch"]="F4"
        receipt_path.unlink(); write_json(receipt_path,r)
        with self.assertRaisesRegex(InvalidDraft,"matching independent"):
            assemble(self.prepared,self.run,self.output)

if __name__=="__main__":
    unittest.main()
