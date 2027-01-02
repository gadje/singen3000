"""Fail-closed, private chordal GPT consensus -> unverified MusicXML draft.

The caller provides a source-specific, reviewed linear playback plan. No score
verification, queue, model inference, publication, or API call occurs here.
Only simple synchronous divisi is supported; independent rhythms require a
separate reviewed transcription. A chord rank is not a voice identity unless
explicitly assigned by the operator's plan.
"""
import argparse
from fractions import Fraction
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from gpt_notation import SOL, ASTRA, content_hash, require
from gpt_real_benchmark import agree, full_tie_consensus, midi, norm, scope_entries
from gpt_score import (digest, musicxml_and_mapping, new_dir, read_json,
                       validate_manifest, write_bytes, write_json)
from score_xml import score


def reviewed_consensus(result, entries):
    require(result.get("format")=="ueben-real-benchmark-1" and result.get("score_verified") is False,
            "Expected private, unverified benchmark")
    scope=result["scope"]
    require(result.get("source_sha256")==scope["source_sha256"],"Source binding mismatch")
    records=result["chunks"]
    require(isinstance(records,list) and len(records)==len(entries),"Incomplete chunks")
    combined=[]
    for record,(_,spec,_) in zip(records,entries):
        require(record["spec"]==spec,"Source crop or scope changed")
        passes=record["passes"]
        require(isinstance(passes,list) and 2<=len(passes)<=4,"Missing independent readings")
        # Recompute structural validity from raw readings, rather than accepting
        # a stored validity flag or a forged/edited normalized JSON body.
        last=passes[-2:]
        require(last[0]["model"]==last[1]["model"] and last[0]["model"] in (SOL,ASTRA),
                "Missing matching-model reading pair")
        for p in last:
            require(p.get("valid") is True and norm(spec,p["raw"])==p["normalized"],"Reading failed revalidation")
        consensus=agree(passes,last[0]["model"])
        require(consensus is not None and consensus==record["agreed"],"No independent consensus")
        combined.extend(consensus["bars"])
    require(full_tie_consensus(records),"Incomplete or broken cross-system ties")
    require([b["bar"] for b in combined]==list(range(1,scope["bar_count"]+1)),"Incomplete score coverage")
    return combined


def normalize(scope,bars,plan):
    require(isinstance(plan,dict) and set(plan)=={"format","source_sha256","scope_sha256","title","composer","bpm",
            "meter","marks","staves","linear_playback_reviewed","divisi_assignment_reviewed"},"Invalid private playback plan")
    require(plan["format"]=="ueben-chord-playback-plan-1" and plan["source_sha256"]==scope["source_sha256"]
            and plan["scope_sha256"]==content_hash(scope),"Plan not bound to exact source scope")
    require(plan["linear_playback_reviewed"] is True and plan["divisi_assignment_reviewed"] is True,
            "Review tempo/marks/repeats and divisi assignments first")
    require(isinstance(plan["meter"],list) and len(plan["meter"])==2 and all(type(v) is int and v>0 for v in plan["meter"]),"Explicit written meter required")
    beats,beat_type=plan["meter"]
    require(Fraction(beats*4,beat_type)==Fraction(*scope["quarters_per_bar"]),"Meter conflicts with source scope")
    require(isinstance(plan["staves"],dict) and set(plan["staves"])==set(scope["lanes"]),"Every printed stave requires a plan")
    lanes=[]
    for stave,offset in scope["lanes"].items():
        cfg=plan["staves"][stave]
        require(isinstance(cfg,dict) and set(cfg)=={"parts","unison"} and isinstance(cfg["parts"],list)
                and 1<=len(cfg["parts"])<=2,"Require one or two assigned voices per stave")
        require(cfg["unison"]==("both" if len(cfg["parts"])==2 else "single"),"Explicit unison duplication policy required")
        for part in cfg["parts"]:
            require(isinstance(part,dict) and set(part)=={"part","label"},"Invalid voice mapping")
            lanes.append({"lane":part["part"],"part":part["part"],"label":part["label"],"written_to_sounding_octaves":offset})
    m={"format":"ueben-gpt-score-1","source_sha256":scope["source_sha256"],
       "source_reviewed_for_transcription":True,"render_permission_confirmed":True,"source_scope_complete":True,
       "title":plan["title"],"composer":plan["composer"],"bpm":plan["bpm"],"lanes":lanes,"ignored_source_lanes":[],
       "bars":[{"bar":i,"beats":beats,"beat_type":beat_type,"quarters_numerator":scope["quarters_per_bar"][0],
                "quarters_denominator":scope["quarters_per_bar"][1]} for i in range(1,scope["bar_count"]+1)],
       "chunks":scope["chunks"],"marks":plan["marks"]}
    validate_manifest(m)
    combined=[]; pending={}
    for bar in bars:
        output=[]
        for lane in bar["lanes"]:
            stave=lane["lane"]; parts=plan["staves"][stave]["parts"]; n=len(parts)
            streams=[[] for _ in parts]
            for e in lane["events"]:
                pitches=sorted(e["p"],key=lambda p:midi(p,0),reverse=True)
                require(len(pitches)<=n and len({midi(p,0) for p in pitches})==len(pitches),"Unsupported chord size or enharmonic duplicate")
                if not pitches: pitches=[None]*n
                elif len(pitches)==1 and n==2: pitches*=2
                # If ranks move during a tie, refuse rather than inferring a
                # voice crossing or reallocating a sustained note.
                require(not e["l"] or any(p is not None and p not in e["te"] for p in pitches),
                        "Printed lyric on fully tied continuation requires review")
                for i,p in enumerate(pitches):
                    code=parts[i]["part"]; ts=p in e["ts"]; te=p in e["te"]
                    require((pending.get(code)==p and p is not None) if te else pending.get(code) is None,
                            "Tie changes assigned voice; explicit independent lines required")
                    pending[code]=p if ts else None
                    streams[i].append({"kind":"rest" if p is None else "note","pitch":p,
                       "quarters_numerator":e["n"],"quarters_denominator":e["d"],
                       "lyric":None if p is None or te else e["l"],"syllabic":None if p is None or te else e["sy"],
                       "tie_start":ts,"tie_stop":te})
            for part,events in zip(parts,streams):output.append({"lane":part["part"],"events":events})
        combined.append({"bar":bar["bar"],"lanes":output})
    require(not any(pending.values()),"Unclosed assigned voice tie")
    return m,combined


def assemble(source,result_path,plan_path,out):
    os.umask(0o077)
    result=read_json(result_path);plan=read_json(plan_path)
    with TemporaryDirectory() as td:
        entries=scope_entries(source,result["scope"],Path(td)/"crops")
        bars=reviewed_consensus(result,entries)
    m,combined=normalize(result["scope"],bars,plan)
    xml,mapping=musicxml_and_mapping(m,combined)
    # Validate MusicXML before writing the immutable private draft directory.
    with TemporaryDirectory() as td:
        provisional=Path(td)/"draft.musicxml";write_bytes(provisional,xml)
        parsed=score(provisional,mapping)
    out=new_dir(out)
    write_bytes(out/"draft.musicxml",xml);write_json(out/"mapping.json",mapping)
    receipt={"format":"ueben-chord-draft-1","source_sha256":result["source_sha256"],
             "benchmark_sha256":digest(result_path),"plan_sha256":digest(plan_path),
             "musicxml_sha256":digest(out/"draft.musicxml"),"mapping_sha256":content_hash(mapping),
             "review_required":True,"score_verified":False,"render_permission_confirmed":False,
             "parts":len(parsed["parts"]),"bars":len(parsed["printed_bars"])}
    write_json(out/"draft-receipt.json",receipt)
    return receipt


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("source","result","plan","out"):p.add_argument(name,type=Path)
    a=p.parse_args(); r=assemble(a.source,a.result,a.plan,a.out)
    print(f"Private unverified draft: {r['parts']} parts, {r['bars']} bars; score review still required")

if __name__=="__main__":main()
