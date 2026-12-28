"""One-shot private Fly smoke: PDF -> mocked GPT -> reviewed synthetic job -> real voices.

Never takes a user PDF, calls an API, touches the live queue, or publishes.
All generated data is temporary on the already provisioned encrypted volume.
"""
import fcntl
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT=Path("/data")
APP=Path("/app")
UID=GID=10001
os.umask(0o077)

def need(ok,message):
    if not ok: raise RuntimeError(message)

def run(args,timeout,**kwargs):
    subprocess.run(args,cwd=APP,check=True,timeout=timeout,**kwargs)

def boot():
    signal.alarm(900)
    need(os.getuid()==0 and os.path.ismount(ROOT) and not ROOT.is_symlink(),
         "Expected mounted private data volume; refuse fallback")
    os.chown(ROOT,UID,GID); os.chmod(ROOT,0o700)
    os.setgroups([]); os.setgid(GID); os.setuid(UID)
    need(os.geteuid()==UID and os.getegid()==GID,"Could not drop privileges")
    need(not any(os.environ.get(k) for k in ("FLY_API_TOKEN","OPENAI_API_KEY","ANTHROPIC_API_KEY","GITHUB_TOKEN","GOOGLE_APPLICATION_CREDENTIALS")),
         "No service credentials allowed in this synthetic test")

def smoke(tmp):
    from reportlab.pdfgen import canvas
    from gpt_score import prepare,transcribe,assemble,digest,write_json,read_json
    from gpt_notation import SOL
    from score_prepare import draft,compile_review,inventory,MANIFEST
    from score_xml import pitch

    # Original two-note engineering fixture. The PDF prints the exact pitch,
    # rhythm and lyric references, not an actual choir or copyrighted score.
    # This validates conversion/transport; it is not a vision accuracy test.
    lanes=["S1","S2","A2","T","B"]
    pitches={p:(("D4","E4") if p in ("S1","S2","A2") else ("D3","E3")) for p in lanes}
    source=tmp/"synthetic.pdf"
    c=canvas.Canvas(str(source),pagesize=(400,320))
    c.setFont("Helvetica-Bold",13); c.drawString(20,300,"Original two-note technical test")
    c.setFont("Helvetica",10); c.drawString(20,280,"1/4, quarter = 60. Each printed note has lyric la.")
    c.drawString(20,250,"Part"); c.drawString(100,250,"Bar 1"); c.drawString(240,250,"Bar 2")
    for j,p in enumerate(lanes):
        y=225-34*j; c.drawString(20,y,p)
        for i,x in enumerate((100,240)): c.drawString(x,y,pitches[p][i]+" quarter la")
    c.showPage(); c.save()
    manifest={"format":"ueben-gpt-score-1","source_sha256":digest(source),
              "source_reviewed_for_transcription":True,"render_permission_confirmed":True,
              "source_scope_complete":True,"title":"Synthetic transcription handoff","composer":"Original technical fixture",
              "bpm":60,"lanes":[{"lane":p,"part":p,"label":p,"written_to_sounding_octaves":0} for p in lanes],
              "ignored_source_lanes":[],"marks":[[1,0.8],[3,0.8]],
              "bars":[{"bar":i,"beats":1,"beat_type":4,"quarters_numerator":1,"quarters_denominator":1} for i in (1,2)],
              "chunks":[{"page":1,"bbox":[100,1600,5750,8500],"bars":[1]},
                        {"page":1,"bbox":[100,1600,9900,8500],"bars":[2]}]}
    write_json(tmp/"manifest.json",manifest)
    prepare(source,tmp/"manifest.json",tmp/"prepared")
    calls=[]
    def mock(model,prompt,spec,crop,schema):
        calls.append(model)
        need(model==SOL and crop.startswith(b"\x89PNG\r\n\x1a\n"),"Unexpected mock request")
        bar=spec["bars"][0]["bar"]
        return {"bars":[{"bar":bar,"lanes":[{"lane":p,"events":[
            {"kind":"note","pitch":pitches[p][bar-1],"quarters_numerator":1,"quarters_denominator":1,
             "lyric":"la","syllabic":"single","tie_start":False,"tie_stop":False,"uncertain":False}]} for p in lanes]}],"issues":[]}
    need(transcribe(tmp/"prepared",tmp/"run",mock),"Synthetic transcription blocked")
    need(calls==[SOL]*4,"Expected two independent mock passes per chunk")
    receipt=assemble(tmp/"prepared",tmp/"run",tmp/"assembled")
    need(receipt["parts"]==5 and receipt["bars"]==2 and receipt["review_required"] is True
         and receipt["score_verified"] is False,"Draft boundary failed")
    xml=tmp/"assembled"/"draft.musicxml"; mapping=read_json(tmp/"assembled"/"mapping.json")
    models=ROOT/"runtime"/"models"
    review=draft(source,xml,mapping,models)
    need(review["score_verified"] is False and review["render_permission_confirmed"] is False,
         "Score preparation unexpectedly approved the draft")
    # Verify exact original fixture, including all notes and lyrics, before
    # marking this *synthetic test only* reviewed.
    expected={"D4":62,"E4":64,"D3":50,"E3":52}
    for p in review["score"]["parts"]:
        name=p["part"]; notes=p["notes"]
        need([n["midi"] for n in notes]==[expected[x] for x in pitches[name]]
             and [n["q_start"] for n in notes]==["0","1"]
             and all(n["q_duration"]=="1" and n["lyric"]["text"]=="la" for n in notes),
             "Synthetic source-to-score mismatch")
        voice=MANIFEST["assignments"][name]
        phones,langs=inventory(models,voice)
        selected=next((x for x in (["en/l","en/aa"],["l","aa"]) if all(y in phones for y in x)),None)
        need(selected is not None and (not langs or "en" in langs),"Missing exact synthetic la phones")
        for n in notes:
            review["pronunciations"][n["id"]]={"confirmed":True,"phonemes":selected,"nucleus":1,"language":"en"}
    review.update(score_verified=True,render_permission_confirmed=True,reviewed_by="Original synthetic fixture checks")
    job,metadata=compile_review(source,xml,review,models)
    need(len(job["parts"])==5 and len(metadata["music"])==10,"Synthetic compiler note count mismatch")
    write_json(tmp/"job.json",job); write_json(tmp/"metadata.json",metadata)
    print("SYNTHETIC_GPT_HANDOFF: two source crops, four mock passes, five parsed voice lanes, ten checked notes; explicit fixture review passed",flush=True)
    audio=tmp/"audio"; audio.mkdir()
    start=time.monotonic()
    with (ROOT/"runtime"/"queue.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run([sys.executable,"-I",str(APP/"render_job.py"),str(ROOT/"runtime"),str(tmp/"job.json"),str(audio)],
            900,pass_fds=(lock.fileno(),))
    report=read_json(audio/"report.json")
    need(len(report["parts"])==5 and sum(p["checked_sustained_runs"] for p in report["parts"])==10,
         "Actual pitch QA did not cover all ten notes")
    print(f"SYNTHETIC_GPT_RENDER: five real stems; ten sustained notes passed pitch QA in {time.monotonic()-start:.1f}s",flush=True)

if __name__=="__main__":
    boot()
    db=ROOT/"queue.sqlite3"
    need(db.is_file() and not db.is_symlink(),"Expected existing empty staging queue")
    with sqlite3.connect(f"file:{db}?mode=ro",uri=True) as conn:
        need(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]==0,"Refuse to touch nonempty queue")
    with (ROOT/"install.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run([sys.executable,str(APP/"worker.py"),"--data",str(ROOT),"verify"],400)
        probe=ROOT/"runtime-probes"; probe.mkdir(mode=0o700,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=probe,prefix="gpt-handoff-") as tmp:
            smoke(Path(tmp))
    with sqlite3.connect(f"file:{db}?mode=ro",uri=True) as conn:
        need(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]==0,"Staging queue unexpectedly changed")
    print("GPT_PIPELINE_READY: synthetic PDF -> mock GPT -> MusicXML -> verified model phones -> real rendered stems; empty queue preserved",flush=True)
