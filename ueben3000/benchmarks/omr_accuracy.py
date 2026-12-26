"""Reproducible, original technical SATB OMR benchmark; no real score or audio."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from itertools import permutations
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

# Four bars of deliberately artificial note patterns, not a quotation of any work.
# Include rests, explicit accidentals, ties, different rhythms and voice overlap.
PARTS = {
    "S": ["c''4 d''4 e''2", "fis''4. e''8 d''4 c''4", "r8 c''8 b'4 a'2", "g'2~ g'4 a'4"],
    "A": ["e'2 g'4 a'4", "a'2. g'4", "g'4 fis'4 e'2", "d'4 e'4 fis'2"],
    "T": ["c'4 b4 a2", "g4. a8 b4 d'4", "r4 e'4 d'4 c'4", "b2 a4 g4"],
    "B": ["c2 g,2", "d4 e4 f4 g4", "a2 r4 f4", "g2. c4"],
}
SYLLABLES = {
    "S": "la no me ri ta so ne do mi fa lu be ra".split(),
    "A": "mo fa di se lu na ta re mi so da".split(),
    "T": "ta mi vo ra na le po do ti se ma nu".split(),
    "B": "du na fe lo sa ne ti ma ru do".split(),
}
PITCH = {"c":0,"d":2,"e":4,"f":5,"g":7,"a":9,"b":11}
DURATION = {"1":F(4),"2":F(2),"4":F(1),"8":F(1,2)}
LAYOUTS = {"separate":[["S"],["A"],["T"],["B"]], "condensed":[["S","A"],["T","B"]]}

def expected(part, with_lyrics):
    out=[]
    next_lyric=0
    previous_tie=False
    for bar, tokens in enumerate(PARTS[part],1):
        onset=F(0)
        for token in tokens.split():
            m=re.fullmatch(r"([a-gr])(is|es)?([',]*)([1248])(\.?)(~?)",token)
            assert m, token
            note, accidental, octave, length, dot, tie=m.groups()
            dur=DURATION[length]*(F(3,2) if dot else 1)
            midi=None if note=="r" else 48+12*(octave.count("'")-octave.count(","))+PITCH[note]+({"is":1,"es":-1}.get(accidental,0))
            lyric=None
            if midi is not None and not previous_tie and with_lyrics:
                lyric=SYLLABLES[part][next_lyric % len(SYLLABLES[part])]
                next_lyric+=1
            ties=tuple(x for x,yes in (("start",bool(tie)),("stop",previous_tie)) if yes)
            out.append((bar,onset,dur,midi,lyric,ties))
            onset+=dur
            previous_tie=bool(tie)
        assert onset==4,(part,bar,onset)
    return out

def lyric_text(part):
    return " ".join(e[4] for e in expected(part,True) if e[4] is not None)

def engraving(layout):
    staves=[]
    for i,group in enumerate(LAYOUTS[layout]):
        clef="treble" if group[0] in ("S","A") else "bass"
        # Separate tenor in conventional octave-transposing treble clef; the
        # comparison uses sounding pitch, accounting for an explicit octave change.
        if layout=="separate" and group==["T"]:
            clef="treble_8"
        voices=[]
        for j,part in enumerate(group):
            direction=(r"\voiceOne " if j==0 else r"\voiceTwo ") if len(group)>1 else ""
            music=(r'\clef "'+clef+r'" \key c \major \time 4/4 ' if j==0 else "")+" | ".join(PARTS[part])+r' \bar "|."'
            voices.append(r'\new Voice = "'+part+'" { '+direction+music+" }")
        name=("/".join(group))
        staff=r'\new Staff \with { instrumentName = "'+name+r'" } << '+" ".join(voices)+" >>"
        staves.append(staff)
        for part in group:
            if layout=="separate" or part in ("S","B"):
                staves.append(r'\new Lyrics \lyricsto "'+part+'" { '+lyric_text(part)+" }")
    return r'''\version "2.24.0"
\header { title = "Synthetic SATB technical test" subtitle = "Original note patterns for recognition validation" tagline = ##f }
\paper { #(set-paper-size "a4") indent = 14\mm ragged-last = ##f }
\score {
  \new ChoirStaff << '''+"\n".join(staves)+r''' >>
  \layout { }
}
'''

def generate(directory):
    directory.mkdir(parents=True,exist_ok=True)
    for name in LAYOUTS:
        ly=directory/(name+".ly")
        ly.write_text(engraving(name))
        subprocess.run(["lilypond","-dno-point-and-click","-o",str(directory/name),str(ly)],check=True,timeout=90)
        assert (directory/(name+".pdf")).is_file()

def actual_score(path):
    sys.path.insert(0,"/app")
    from score_xml import load_xml, pitch
    root=load_xml(path)
    staves=[]
    for part in root.findall("part"):
        tracks=defaultdict(list)
        div=F(1)
        octave_changes={}
        for i,bar in enumerate(part.findall("measure"),1):
            cur=F(0); prev=F(0)
            for e in bar:
                if e.tag=="attributes":
                    if e.find("divisions") is not None: div=F(e.findtext("divisions"))
                    for trans in e.findall("transpose"):
                        octave_changes[trans.get("number","1")]=int(trans.findtext("chromatic","0"))+12*int(trans.findtext("octave-change","0"))
                elif e.tag in ("backup","forward"):
                    dur=F(e.findtext("duration"))/div
                    cur+=dur if e.tag=="forward" else -dur
                elif e.tag=="note" and e.find("grace") is None:
                    if e.find("duration") is None: continue
                    dur=F(e.findtext("duration"))/div
                    onset=prev if e.find("chord") is not None else cur
                    if e.find("chord") is None: prev=cur; cur+=dur
                    staff=e.findtext("staff","1"); voice=e.findtext("voice","1")
                    midi=None if e.find("rest") is not None else pitch(e)+octave_changes.get(staff,0)
                    lyric="".join(x.text or "" for x in e.findall("lyric/text")) or None
                    ties=tuple(sorted({t.get("type") for t in (e.findall("tie") or e.findall("notations/tied")) if t.get("type") in ("start","stop")}))
                    tracks[staff].append((i,onset,dur,midi,lyric,ties,voice))
        for staff, events in sorted(tracks.items(),key=lambda kv:int(kv[0])):
            staves.append(events)
    return staves

def counts(events, fields, selected=lambda e:True):
    return Counter(tuple(e[j] for j in fields) for e in events if selected(e))

def measure(a,b):
    return {"matched":sum((a&b).values()),"expected":sum(a.values()),"detected":sum(b.values())}

def compare(layout, actual):
    want=LAYOUTS[layout]
    out={"expected_staves":len(want),"detected_staves":len(actual),"staves":[]}
    if len(want)!=len(actual):
        out["warning"]="Staff count mismatch; positional comparison unreliable"
    for i,group in enumerate(want):
        ref=[e for p in group for e in expected(p,layout=="separate" or p in ("S","B"))]
        got=actual[i] if i<len(actual) else []
        pitched=lambda e:e[3] is not None
        rest=lambda e:e[3] is None
        lyric=lambda e:e[3] is not None and e[4] is not None
        tied=lambda e:e[3] is not None and bool(e[5])
        metrics={}
        for name,fields,pred in [
            ("pitch_and_onset",(0,1,3),pitched),
            ("exact_note",(0,1,2,3),pitched),
            ("exact_rest",(0,1,2),rest),
            ("lyric_on_exact_note",(0,1,2,3,4),lyric),
            ("tie_on_exact_note",(0,1,2,3,5),tied),
        ]:
            metrics[name]=measure(counts(ref,fields,pred),counts(got,fields,pred))
        # Select a one-to-one voice mapping based on matched notes, not voice numbers.
        # Octave, note position and length must all agree.
        voices=sorted({e[6] for e in got if pitched(e)})
        voice_refs=[counts(expected(p,False),(0,1,2,3),pitched) for p in group]
        voice_got=[counts([e for e in got if e[6]==v],(0,1,2,3),pitched) for v in voices]
        while len(voice_got)<len(group): voice_got.append(Counter())
        best=max((sum(sum((a&b).values()) for a,b in zip(voice_refs,perm)) for perm in permutations(voice_got,len(group))),default=0)
        metrics["exact_note_and_voice"]={"matched":best,"expected":sum(sum(a.values()) for a in voice_refs),"detected":sum(sum(a.values()) for a in voice_got)}
        out["staves"].append({"parts":group,"detected_voices":voices,**metrics})
    if len(want)==len(actual):
        out["totals"]={key:{stat:sum(r[key][stat] for r in out["staves"]) for stat in ("matched","expected","detected")} for key in ("pitch_and_onset","exact_note","exact_rest","lyric_on_exact_note","tie_on_exact_note","exact_note_and_voice")}
    return out

def run(directory):
    sys.path.insert(0,"/app")
    from omr_draft import run as convert
    for layout in LAYOUTS:
        with tempfile.TemporaryDirectory(prefix="accuracy-") as temp:
            start=time.monotonic()
            out=Path(temp)/"draft"
            try:
                receipt=convert(directory/(layout+".pdf"),out,Path("/opt/audiveris/bin/Audiveris"))
                result=compare(layout,actual_score(out/receipt["exports"][0]["file"]))
            except Exception as e:
                result={"error":f"{type(e).__name__}: {e}"}
                log=out/"audiveris.log"
                if log.exists(): print(log.read_text(errors="replace")[-3000:],flush=True)
            result["elapsed_seconds"]=round(time.monotonic()-start,1)
            print("OMR_BENCHMARK_RESULT "+json.dumps({"layout":layout,**result},sort_keys=True),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("generate","run"))
    p.add_argument("directory",type=Path)
    a=p.parse_args()
    (generate if a.mode=="generate" else run)(a.directory.resolve())
