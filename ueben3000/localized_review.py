"""Source-bound single-staff, targeted-bar rereading for uncertain score chunks.

Geometry must come from reviewed or independent source-layout evidence.
Keep each staff's full system width (clef, key, all accidental context,
neighbouring bars); ask the model for only selected contiguous bars. Never
infer missing staff/boundary information or copy uncertain raw note guesses.
"""
from io import BytesIO
from PIL import Image
from gpt_notation import validate_spec, sha, InvalidDraft
from gpt_real_benchmark import norm, require, SCHEMA, PROMPT
from gpt_real_resume import consensus

def reviewed_bands(parent, first, second):
    validate_spec(parent)
    require(isinstance(first,dict) and isinstance(second,dict) and
            set(first)==set(second)==set(parent["lanes"]),"Staff layout incomplete")
    out={}
    last=-1
    for lane in parent["lanes"]:
        a,b=first[lane],second[lane]
        require(all(isinstance(x,list) and len(x)==2 and all(type(v) is int and 0<=v<=10000 for v in x)
                    and x[1]-x[0]>=100 for x in (a,b)),"Invalid staff band")
        require(max(abs(x-y) for x,y in zip(a,b))<=200,"Staff readings disagree")
        lo=max(0,min(a[0],b[0])-50);hi=min(10000,max(a[1],b[1])+50)
        midpoint=(lo+hi)//2
        require(midpoint>last,"Duplicate or out-of-order staff band")
        last=midpoint
        out[lane]=[lo,hi]
    return out

def make_local(parent,parent_png,bands,lane,target_bars):
    validate_spec(parent)
    require(isinstance(parent_png,bytes) and sha(parent_png)==parent["crop_sha256"],
            "Original system crop hash differs")
    require(lane in parent["lanes"] and set(bands)==set(parent["lanes"]),"Unreviewed lane")
    wanted=[b["bar"] for b in parent["bars"]]
    require(isinstance(target_bars,list) and 1<=len(target_bars)<=len(wanted)
            and all(type(b) is int and b in wanted for b in target_bars)
            and target_bars==wanted[wanted.index(target_bars[0]):wanted.index(target_bars[0])+len(target_bars)],
            "Target must be contiguous actual parent bars")
    lo,hi=bands[lane]
    require(type(lo) is int and type(hi) is int and 0<=lo<hi<=10000 and hi-lo>=100,"Invalid reviewed staff band")
    with Image.open(BytesIO(parent_png)) as image:
        require(image.width<=6000 and image.height<=6000 and image.format=="PNG","Unsupported source crop")
        staff=image.crop((0,image.height*lo//10000,image.width,(image.height*hi+9999)//10000)).convert("RGB")
        require(staff.height>=32,"Staff crop too small")
        buf=BytesIO();staff.save(buf,format="PNG");raw=buf.getvalue()
    require(0<len(raw)<=8*1024*1024,"Staff image too large")
    spec=validate_spec({**parent,"crop_sha256":sha(raw),
            "bars":[b for b in parent["bars"] if b["bar"] in target_bars],"lanes":[lane]})
    start=wanted.index(target_bars[0])+1
    prompt=PROMPT+f"\nThis source crop shows the full width of a single reviewed staff: {lane}. " \
      f"The {len(wanted)} bars visible, left to right, correspond to the parent scope's contiguous bars. " \
      f"Return ONLY bars at visible positions {start} through {start+len(target_bars)-1}, using exactly the target labels in the supplied spec. " \
      "Other bars, clef, signature and printed context are there for interpretation, not for transcription. " \
      "Retain tie start/stop markings across target boundaries. If an accidental, lyric, division, tie or context is unclear, record uncertainty rather than guessing."
    return {"parent_crop_sha":parent["crop_sha256"],"spec":spec,"prompt":prompt,"image":raw}

def read_local(local,provider,model,*,pass_id):
    require(isinstance(pass_id,str) and 0<len(pass_id)<=120,"Stable independent pass identity required")
    if hasattr(provider,"begin_pass"):
        provider.begin_pass(pass_id)
    raw=provider(model,local["prompt"],local["spec"],local["image"],SCHEMA)
    try:v=norm(local["spec"],raw)
    except (InvalidDraft,KeyError,ValueError,TypeError):v=None
    return {"parent_crop_sha":local["parent_crop_sha"],"spec":local["spec"],
            "pass":{"pass_id":pass_id,"model":model,"raw":raw,"normalized":v,"valid":v is not None}}

def merge_local(parent,parent_png,bands,regions):
    """Only independent consensus from exact subordinate crops can fill lanes.

    Each region records its exact spec and independent passes. Overlapping
    repeated readings must be identical, not overwrite a different event grid.
    The original parent scope is preserved. Full-score tie checks follow.
    """
    validate_spec(parent)
    grid={b["bar"]:{} for b in parent["bars"]}
    allowed={b["bar"]:b for b in parent["bars"]}
    for region in regions:
        require(region["parent_crop_sha"]==parent["crop_sha256"],"Wrong parent crop")
        spec=validate_spec(region["spec"])
        require(spec["source_sha256"]==parent["source_sha256"] and spec["page"]==parent["page"]
                and len(spec["lanes"])==1 and spec["lanes"][0] in parent["lanes"]
                and all(allowed.get(b["bar"])==b for b in spec["bars"]),"Wrong targeted scope")
        regenerated=make_local(parent,parent_png,bands,spec["lanes"][0],[b["bar"] for b in spec["bars"]])
        require(regenerated["spec"]==spec,"Targeted crop hash does not match reviewed geometry")
        require(2<=len(region["passes"])<=4,"Two independent readings required")
        ids=[p.get("pass_id") for p in region["passes"]]
        require(all(isinstance(i,str) and 0<len(i)<=120 for i in ids) and len(set(ids))==len(ids),
                "Missing or duplicate independent pass identities")
        accepted=consensus(spec,region["passes"])
        require(accepted is not None,"Target passage unresolved")
        lane=spec["lanes"][0]
        for bar in accepted["bars"]:
            current=bar["lanes"][0]["events"]
            old=grid[bar["bar"]].get(lane)
            require(old is None or old==current,"Conflicting overlapping targeted bars")
            grid[bar["bar"]][lane]=current
    raw={"bars":[],"issues":[]}
    for b in parent["bars"]:
        nr=b["bar"];require(set(grid[nr])==set(parent["lanes"]),"Targeted verification incomplete")
        raw["bars"].append({"bar":nr,"lanes":[{"lane":l,"events":grid[nr][l]} for l in parent["lanes"]]})
    return norm(parent,raw)
