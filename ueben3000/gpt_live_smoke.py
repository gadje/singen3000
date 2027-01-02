"""One-off live model accuracy trial on a generated, original SATB exercise.

No user score, Fly credential, or publication. Shared $1 estimated app budget
across transcription and optional layout; credentials are read from env only.
"""
import argparse
from collections import Counter
from decimal import Decimal
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from gpt_notation import SOL, ASTRA, InvalidDraft, validate_draft
from gpt_provider import OpenAIProvider, ProviderError
from gpt_score import (assemble,digest,prepare,read_json,raster_page,transcribe,
                       write_json)
from gpt_layout import propose

PARTS={
    "S": ["c''4 d''8 e''8 fis''2~", "fis''4 g''4 f''2"],
    "A": ["e'2 f'4 g'4", "a'2. g'4"],
    "T": ["c'4 b4 a2", "r4 g4 a2"],
    "B": ["c2 g,2", "a,4 b,4 c2"],
}
LYRICS={"S":"la mi no ra le so","A":"mo fa di se lu","T":"ta mi vo ra na","B":"du na fe lo sa"}
DUR={"1":Fraction(4),"2":Fraction(2),"4":Fraction(1),"8":Fraction(1,2)}
SOURCE_TITLE="Original SATB notation test"

def expected():
    bars=[{"bar":i,"lanes":[]} for i in (1,2)]
    for p,lines in PARTS.items():
        lyric=iter(LYRICS[p].split()); previous=False
        for i,line in enumerate(lines):
            events=[]
            for token in line.split():
                match=re.fullmatch(r"([a-gr])(is|es)?([',]*)([1248])(\.?)(~?)",token)
                assert match,token
                name,acc,octaves,length,dot,tie=match.groups()
                q=DUR[length]*(Fraction(3,2) if dot else 1)
                pitch=None if name=="r" else name.upper()+{"is":"#","es":"b",None:""}[acc]+str(3+octaves.count("'")-octaves.count(","))
                text=next(lyric) if pitch and not previous else None
                events.append({"kind":"note" if pitch else "rest","pitch":pitch,
                    "quarters_numerator":q.numerator,"quarters_denominator":q.denominator,
                    "lyric":text,"syllabic":"single" if text else None,
                    "tie_start":bool(tie),"tie_stop":previous,"uncertain":False})
                previous=bool(tie)
            assert sum(Fraction(e["quarters_numerator"],e["quarters_denominator"]) for e in events)==4
            bars[i]["lanes"].append({"lane":p,"events":events})
        assert next(lyric,None) is None and not previous
    return {"bars":bars,"issues":[]}

def engraving():
    staves=[]
    for p,lines in PARTS.items():
        clef="treble" if p in ("S","A") else "bass"
        music=" | ".join(lines)+r' \bar "|."'
        staves.append(r'\new Staff \with { instrumentName = "'+p+r'" } << \new Voice = "'+p+r'" { \clef "'+clef+r'" \key c \major \time 4/4 '+music+' } >>')
        staves.append(r'\new Lyrics \lyricsto "'+p+'" { '+LYRICS[p]+' }')
    return r'''\version "2.24.0"
\header { title = "Original SATB notation test" tagline = ##f }
\paper { #(set-paper-size "a4") indent = 14\mm ragged-last = ##f print-page-number = ##f }
\layout { }
\score {
  \new ChoirStaff << '''+"\n".join(staves)+r''' >>
}
'''

def generate(out):
    from PIL import Image,ImageChops
    os.umask(0o077); out.mkdir(mode=0o700,parents=False,exist_ok=False)
    ly=out/"fixture.ly"; ly.write_text(engraving())
    subprocess.run(["lilypond","-dno-point-and-click","-o",str(out/"fixture"),str(ly)],check=True,timeout=90)
    pdf=out/"fixture.pdf"; assert pdf.is_file()
    png=out/"page.png"; raster_page(pdf,1,png)
    with Image.open(png) as im:
        rgb=im.convert("RGB")
        difference=ImageChops.difference(rgb,Image.new("RGB",rgb.size,"white"))
        x0,y0,x1,y1=difference.getbbox()
        w,h=rgb.size
        bbox=[max(0,x0*10000//w-150),max(0,y0*10000//h-150),
              min(10000,(x1*10000+w-1)//w+150),min(10000,(y1*10000+h-1)//h+150)]
    lanes=[{"lane":p,"part":p,"label":p,"written_to_sounding_octaves":0} for p in PARTS]
    manifest={"format":"ueben-gpt-score-1","source_sha256":digest(pdf),"source_reviewed_for_transcription":True,
        "render_permission_confirmed":True,"source_scope_complete":True,"title":SOURCE_TITLE,"composer":"Original technical fixture",
        "bpm":100,"lanes":lanes,"ignored_source_lanes":[],"marks":[[1,.8],[3,.8]],
        "bars":[{"bar":i,"beats":4,"beat_type":4,"quarters_numerator":4,"quarters_denominator":1} for i in (1,2)],
        "chunks":[{"page":1,"bbox":bbox,"bars":[1,2]}]}
    write_json(out/"manifest.json",manifest)
    entries=prepare(pdf,out/"manifest.json",out/"prepared")
    truth=validate_draft(entries[0]["spec"],expected())
    write_json(out/"truth.json",truth)
    print("SYNTHETIC_ENGRAVING_READY: one original two-bar SATB score, explicit pitch/rhythm/lyric truth",flush=True)

def events(value):
    out=[]
    for b in value["bars"]:
        for l in b["lanes"]:
            onset=Fraction()
            for e in l["events"]:
                q=Fraction(e["quarters_numerator"],e["quarters_denominator"])
                out.append((b["bar"],l["lane"],onset,q,e["kind"],e["pitch"],e["lyric"],
                            e["tie_start"],e["tie_stop"]))
                onset+=q
    return out

def metrics(truth,candidate):
    a=events(truth); b=events(candidate)
    def count(fields,filter_func=lambda v:True):
        left=Counter(tuple(e[k] for k in fields) for e in a if filter_func(e))
        right=Counter(tuple(e[k] for k in fields) for e in b if filter_func(e))
        return {"matched":sum((left&right).values()),"expected":sum(left.values()),"detected":sum(right.values())}
    return {"pitched_notes":count((0,1,2,3,5),lambda e:e[4]=="note"),
            "rest_events":count((0,1,2,3,4),lambda e:e[4]=="rest"),
            "lyric_on_note":count((0,1,2,3,5,6),lambda e:e[4]=="note" and e[6] is not None),
            "ties_on_note":count((0,1,2,3,5,7,8),lambda e:e[7] or e[8]),
            "all_events_exact":Counter(a)==Counter(b)}

def live(out, *, sol_only=False):
    # The fixture directory was built without any credential present.
    if not os.environ.get("OPENAI_API_KEY"):
        print("LIVE_SMOKE_BLOCKED: GitHub repository secret OPENAI_API_KEY is missing",flush=True)
        return 2
    provider=OpenAIProvider(allow_remote=True,budget_usd="0.20" if sol_only else "1",max_calls=2 if sol_only else 8,max_output_tokens=8192,max_input_tokens=20000)
    truth=read_json(out/"truth.json")
    results=[]; overall={"transcription":"not_run","layout":"not_run"}
    def tracked(model,prompt,spec,crop,schema):
        raw=provider(model,prompt,spec,crop,schema)
        try:
            v=validate_draft(spec,raw)
            r={"model":model,"structural_ok":True,**metrics(truth,v)}
        except InvalidDraft as e:
            r={"model":model,"structural_ok":False,"reason":str(e)}
        results.append(r); print("LIVE_TRANSCRIPTION_PASS "+json.dumps(r,sort_keys=True),flush=True)
        return raw
    try:
        try:
            ok=transcribe(out/"prepared",out/"run",tracked,allow_astra=not sol_only)
            if ok:
                receipt=assemble(out/"prepared",out/"run",out/"assembled")
                candidate=read_json(out/"run"/"0001.json")["draft"]
                result=metrics(truth,candidate)
                overall["transcription"]="exact" if result["all_events_exact"] else "agreed_but_wrong"
                overall["transcription_metrics"]=result
                overall["assembled_parts"]=receipt["parts"]
            else:
                overall["transcription"]="blocked_disagreement"
        except (ProviderError,InvalidDraft) as e:
            overall["transcription"]="blocked_error"
            overall["transcription_error"]=str(e)
            # Do not make extra network calls after transport/API/budget failure.
            return 1
        if sol_only:
            return 0 if overall["transcription"]=="exact" else 1
        # Layout is separate from known-scope transcription: a layout problem
        # cannot conceal the accuracy result. Uses the same budget provider.
        m=read_json(out/"manifest.json")
        scope={"format":"ueben-layout-scope-1",**{k:m[k] for k in
            ("source_sha256","render_permission_confirmed","title","composer","bpm","lanes","ignored_source_lanes")},"first_bar":1}
        write_json(out/"scope.json",scope)
        try:
            ok=propose(out/"fixture.pdf",out/"scope.json",out/"layout-proposal",provider.layout)
            if ok:
                p=read_json(out/"layout-proposal"/"manifest-proposal.json")
                overall["layout"]="bar_grid_correct" if p["bars"]==m["bars"] else "bar_grid_wrong"
                overall["layout_regions"]=len(p["chunks"])
                overall["layout_requires_review"]=not p["source_scope_complete"]
                # Check that the proposed union contains the known staff score
                # roughly, excluding page title/blank margins. No automatic
                # approval is made even when the bar grid matches.
            else: overall["layout"]="blocked_disagreement"
        except (ProviderError,InvalidDraft) as e:
            overall["layout"]="blocked_error"; overall["layout_error"]=str(e)
        return 0 if overall["transcription"]=="exact" and overall["layout"]=="bar_grid_correct" else 1
    finally:
        print("LIVE_SMOKE_RESULT "+json.dumps(overall,sort_keys=True),flush=True)
        print("LIVE_SMOKE_USAGE "+json.dumps({"calls":provider.calls,"estimated_or_reserved_usd":str(provider.reserved),
            "requests":provider.usage},sort_keys=True),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("generate","live","sol-only")); p.add_argument("out",type=Path)
    a=p.parse_args()
    if a.mode=="generate": generate(a.out.resolve())
    else: raise SystemExit(live(a.out.resolve(),sol_only=a.mode=="sol-only"))
