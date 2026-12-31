"""Merge separately retained, independently executed real-score passes offline.

The caller authenticates each encrypted artifact, supplies each run exactly once,
and retains its original cost journal. No API invocation or score approval occurs.
"""
import argparse
from collections import Counter
import copy
from decimal import Decimal
from pathlib import Path
from gpt_notation import SOL, ASTRA, InvalidDraft
from gpt_real_benchmark import norm, require, full_tie_consensus, compare
from gpt_score import read_json, write_json

def normalized_pass(spec, p):
    require(p.get("model") in (SOL,ASTRA), "Unknown model")
    try:
        v=norm(spec,p["raw"])
    except (InvalidDraft,KeyError,TypeError,ValueError):
        v=None
    require(p.get("valid") is (v is not None) and p.get("normalized")==v,
            "Retained pass failed independent normalization")
    return v

def consensus(spec, passes):
    # Count votes only for completely valid normalized independent readings.
    # An equal conflicting consensus remains unresolved.
    options=[]
    for p in passes:
        v=normalized_pass(spec,p)
        if v is not None:
            for x in options:
                if x[0]==v:
                    x[1]+=1; break
            else:
                options.append([v,1])
    options.sort(key=lambda x:x[1], reverse=True)
    if not options or options[0][1]<2 or (len(options)>1 and options[0][1]==options[1][1]):
        return None
    return options[0][0]

def merge(prior, delta):
    require(prior["format"]==delta["format"]=="ueben-real-benchmark-1","Invalid result format")
    require(prior["source_sha256"]==delta["source_sha256"] and prior["scope"]==delta["scope"],
            "Score scope differs")
    require(len(prior["chunks"])==len(delta["chunks"]),"Chunk count differs")
    out=copy.deepcopy(prior)
    for old,new,rec in zip(prior["chunks"],delta["chunks"],out["chunks"]):
        require(old["spec"]==new["spec"],"Source/crop hash or scope differs")
        require(old["passes"] and isinstance(new["passes"],list),"Prior first pass missing")
        rec["passes"]+=copy.deepcopy(new["passes"])
        require(all(n<=2 for n in Counter(p["model"] for p in rec["passes"]).values()),
                "Duplicate or excess independent same-model passes")
        rec["agreed"]=consensus(rec["spec"],rec["passes"])
    out["score_verified"]=False
    out["stop"]=delta["stop"]
    a,b=prior["usage"],delta["usage"]
    out["usage"]={"calls":a["calls"]+b["calls"],"estimated_or_reserved_usd":str(
        Decimal(a["estimated_or_reserved_usd"])+Decimal(b["estimated_or_reserved_usd"])),
        "requests":a["requests"]+b["requests"]}
    require(Decimal(out["usage"]["estimated_or_reserved_usd"])>=0,"Invalid costs")
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("prior",type=Path);p.add_argument("delta",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    result=merge(read_json(a.prior),read_json(a.delta))
    write_json(a.output,result)
    print("Combined agreement bars:",sum(len(c["spec"]["bars"]) for c in result["chunks"] if c["agreed"] is not None))
    print("Complete tie consensus:",full_tie_consensus(result["chunks"]))
    print("Estimated or reserved USD:",result["usage"]["estimated_or_reserved_usd"])
