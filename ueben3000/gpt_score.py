"""Private, source-bound PDF -> GPT notation chunks -> *draft* MusicXML.

The operator supplies a reviewed layout/scope manifest. Nothing generated here
is marked score-verified, sent to DiffSinger, or published. Keep this directory
outside Git and use only authorised, supplied music.
"""
import argparse
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from gpt_notation import (
    SHA256, LANE, InvalidDraft, content_hash, duration, keys, require,
    route_chunk, sha, validate_draft, validate_spec,
)
from job_format import PARTS
from score_xml import score

MAX_SOURCE = 20 * 1024 * 1024
MAX_JSON = 16 * 1024 * 1024
MAX_CROP = 8 * 1024 * 1024
MAX_BARS = 1000
MAX_PAGES = 100
SCALE_TO = 3600

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def private_file(path):
    require(path.is_file() and not path.is_symlink(), "Expected an ordinary private file")
    return path

def read_json(path):
    private_file(path)
    require(path.stat().st_size <= MAX_JSON, "Private JSON exceeds size limit")
    def unique(pairs):
        d={}
        for k,v in pairs:
            require(k not in d,"Duplicate JSON field")
            d[k]=v
        return d
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)

def write_bytes(path, data):
    with path.open("xb") as f:
        f.write(data)
    path.chmod(0o600)

def write_json(path, value):
    data=(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode()
    require(len(data)<=MAX_JSON,"Private JSON exceeds size limit")
    write_bytes(path,data)

def new_dir(path):
    path.mkdir(mode=0o700,parents=False,exist_ok=False)
    return path

def safe_text(v, limit):
    return isinstance(v,str) and 0<len(v.strip()) and len(v)<=limit and not re.search(r'[<>&"\x00-\x1f]',v)

def validate_manifest(m):
    keys(m,("format","source_sha256","source_reviewed_for_transcription",
            "render_permission_confirmed","source_scope_complete","title","composer",
            "bpm","lanes","ignored_source_lanes","bars","chunks","marks"))
    require(m["format"]=="ueben-gpt-score-1","Unknown score scope version")
    require(isinstance(m["source_sha256"],str) and SHA256.fullmatch(m["source_sha256"]),"Invalid source SHA")
    require(all(m[k] is True for k in ("source_reviewed_for_transcription","render_permission_confirmed","source_scope_complete")),
            "Explicit source scope and private rendering permission required")
    require(safe_text(m["title"],100) and safe_text(m["composer"],80),"Explicit title/composer required")
    require(type(m["bpm"]) is int and 30<=m["bpm"]<=200,"Explicit fixed quarter-note BPM required")
    lanes=m["lanes"]
    require(isinstance(lanes,list) and 1<=len(lanes)<=12,"Expected explicit vocal lane mappings")
    seen=set(); codes=set(); labels=set()
    for l in lanes:
        keys(l,("lane","part","label","written_to_sounding_octaves"))
        require(isinstance(l["lane"],str) and LANE.fullmatch(l["lane"]) and l["lane"] not in seen,
                "Invalid or duplicate lane")
        require(isinstance(l["part"],str) and l["part"] in PARTS and l["part"] not in codes,"Invalid or duplicate voice assignment")
        require(safe_text(l["label"],32) and l["label"] not in labels,"Invalid or duplicate voice label")
        require(type(l["written_to_sounding_octaves"]) is int and l["written_to_sounding_octaves"] in (-1,0,1),
                "Explicit sounding-octave offset required")
        seen.add(l["lane"]); codes.add(l["part"]); labels.add(l["label"])
    ignored=m["ignored_source_lanes"]
    require(isinstance(ignored,list) and len(ignored)<=24,"Invalid ignored source lane list")
    for item in ignored:
        keys(item,("label","reason"))
        require(safe_text(item["label"],80) and safe_text(item["reason"],200),"Ignored source lane needs explicit reason")
    bars=m["bars"]
    require(isinstance(bars,list) and 1<=len(bars)<=MAX_BARS,"Invalid bar count")
    for i,b in enumerate(bars):
        keys(b,("bar","beats","beat_type","quarters_numerator","quarters_denominator"))
        require(type(b["bar"]) is int and 0<=b["bar"]<=1000 and (not i or b["bar"]==bars[i-1]["bar"]+1),
                "Bar labels must be unique contiguous integers")
        require(type(b["beats"]) is int and 1<=b["beats"]<=32 and type(b["beat_type"]) is int
                and b["beat_type"] in (1,2,4,8,16,32,64),"Unsupported meter")
        q=duration(b["quarters_numerator"],b["quarters_denominator"])
        nominal=Fraction(b["beats"]*4,b["beat_type"])
        require(q==nominal or (i in (0,len(bars)-1) and q<nominal),
                "Only explicitly specified first/final pickup lengths may be short")
    marks=m["marks"]
    require(isinstance(marks,list) and len(marks)>=2 and all(
        isinstance(x,list) and len(x)==2 and type(x[0]) is int and type(x[1]) in (int,float)
        and math.isfinite(x[1]) and .05<=x[1]<=1.3 for x in marks),"Explicit reviewed dynamics marks required")
    require(marks[0][0]==1 and marks[-1][0]==len(bars)+1 and all(a[0]<b[0] for a,b in zip(marks,marks[1:])),
            "Dynamics must span all bars in order")
    chunks=m["chunks"]
    require(isinstance(chunks,list) and 1<=len(chunks)<=MAX_BARS,"Invalid chunk count")
    covered=[]; previous_page=0
    for ch in chunks:
        keys(ch,("page","bbox","bars"))
        require(type(ch["page"]) is int and previous_page<=ch["page"]<=MAX_PAGES and ch["page"]>=1,
                "Chunks must be in source page order")
        previous_page=ch["page"]
        # Integer ten-thousandths of the rasterised page, from top left.
        bbox=ch["bbox"]
        require(isinstance(bbox,list) and len(bbox)==4 and all(type(v) is int and 0<=v<=10000 for v in bbox)
                and bbox[0]<bbox[2] and bbox[1]<bbox[3],"Invalid source crop bounds")
        require(isinstance(ch["bars"],list) and 1<=len(ch["bars"])<=8 and all(type(v) is int for v in ch["bars"]),
                "Chunk must have 1-8 explicit bar labels")
        covered.extend(ch["bars"])
    require(covered==[b["bar"] for b in bars],"Chunks must cover every bar exactly once, in order")
    return m

def chunk_spec(m,ch,crop_bytes):
    bars={b["bar"]:b for b in m["bars"]}
    return validate_spec({
        "format":"ueben-transcription-chunk-1","source_sha256":m["source_sha256"],
        "crop_sha256":sha(crop_bytes),"page":ch["page"],
        "bars":[{k:bars[n][k] for k in ("bar","quarters_numerator","quarters_denominator")} for n in ch["bars"]],
        "lanes":[l["lane"] for l in m["lanes"]],
        "source_reviewed_for_transcription":True,"render_permission_confirmed":True,
    })

def validate_pdf(path, expected):
    private_file(path)
    require(0<path.stat().st_size<=MAX_SOURCE,"Expected source PDF up to 20 MiB")
    with path.open("rb") as f:
        require(f.read(5)==b"%PDF-","Not a PDF")
    require(digest(path)==expected,"Original source PDF digest mismatch")

def raster_page(pdf,page,path):
    # Poppler is deliberately invoked as a local program without inherited
    # credentials and never through a shell. Deploy in a network-isolated
    # low-privilege preparer, separate from the remote transcription provider.
    env={"PATH":os.defpath,"HOME":str(path.parent),"LANG":"C.UTF-8","LC_ALL":"C.UTF-8"}
    # On a local development machine, the installed CLI may reside outside
    # os.defpath; resolve the executable explicitly, but don't inherit env.
    executable=shutil.which("pdftoppm")
    require(executable is not None,"Install poppler-utils (pdftoppm)")
    try:
        ret=subprocess.run([executable,"-f",str(page),"-l",str(page),"-scale-to",str(SCALE_TO),
                            "-png","-singlefile",str(pdf),str(path.with_suffix(""))],
                           env=env,cwd=path.parent,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=90)
    except (OSError,subprocess.TimeoutExpired):
        raise InvalidDraft("PDF page rasterisation failed") from None
    require(ret.returncode==0 and path.is_file() and not path.is_symlink(),"PDF page rasterisation failed; inspect source page")

def prepare(source,manifest,out,*,raster=raster_page):
    """Rasterise review-approved source scopes and bind every exact crop."""
    from PIL import Image
    os.umask(0o077)
    source=Path(source).absolute(); manifest=Path(manifest); out=Path(out).absolute()
    m=validate_manifest(read_json(manifest))
    validate_pdf(source,m["source_sha256"])
    new_dir(out)
    # Copy exact supplied PDF privately, to keep the crop provenance stable.
    target=out/"source.pdf"
    with source.open("rb") as f:
        write_bytes(target,f.read(MAX_SOURCE+1))
    validate_pdf(target,m["source_sha256"])
    write_json(out/"manifest.json",m)
    crops=new_dir(out/"crops"); result=[]
    with tempfile.TemporaryDirectory(prefix="raster-",dir=out) as tmp:
        page_path=Path(tmp)/"page.png"; previous=None
        for i,ch in enumerate(m["chunks"],1):
            if ch["page"]!=previous:
                if page_path.exists(): page_path.unlink()
                raster(target,ch["page"],page_path); previous=ch["page"]
            with Image.open(page_path) as page:
                require(page.format=="PNG" and 0<page.width<=SCALE_TO and 0<page.height<=SCALE_TO,
                        "Unexpected raster dimensions")
                x0,y0,x1,y1=ch["bbox"]
                px=(page.width*x0//10000,page.height*y0//10000,
                    (page.width*x1+9999)//10000,(page.height*y1+9999)//10000)
                crop=page.crop(px).convert("RGB")
                require(crop.width>=64 and crop.height>=32,"Crop too small to transcribe")
                name=f"{i:04d}.png"; dest=crops/name
                with dest.open("xb") as f: crop.save(f,format="PNG")
                dest.chmod(0o600)
            require(dest.stat().st_size<=MAX_CROP,"Crop too large; split scope or reduce raster size")
            data=dest.read_bytes()
            result.append({"index":i,"spec":chunk_spec(m,ch,data)})
    write_json(out/"prepared.json",{"format":"ueben-gpt-prepared-1","manifest_sha256":content_hash(m),"chunks":result})
    return result

def load_prepared(prepared):
    prepared=Path(prepared).absolute()
    m=validate_manifest(read_json(prepared/"manifest.json"))
    validate_pdf(prepared/"source.pdf",m["source_sha256"])
    info=read_json(prepared/"prepared.json")
    keys(info,("format","manifest_sha256","chunks"))
    require(info["format"]=="ueben-gpt-prepared-1" and info["manifest_sha256"]==content_hash(m),
            "Prepared scope manifest changed")
    entries=info["chunks"]
    require(isinstance(entries,list) and len(entries)==len(m["chunks"]),"Prepared crop count mismatch")
    for i,(entry,ch) in enumerate(zip(entries,m["chunks"]),1):
        keys(entry,("index","spec"))
        require(entry["index"]==i,"Prepared chunk order mismatch")
        path=private_file(prepared/"crops"/f"{i:04d}.png")
        require(0<path.stat().st_size<=MAX_CROP,"Prepared crop exceeds limit")
        data=path.read_bytes()
        require(data.startswith(b"\x89PNG\r\n\x1a\n") and entry["spec"]==chunk_spec(m,ch,data),
                "Prepared crop integrity or scope mismatch")
    return m,entries

def transcribe(prepared,out,provider,*,allow_astra=True):
    """Run bounded, independent passes. A blocked chunk stops this run."""
    os.umask(0o077)
    prepared=Path(prepared).absolute(); out=Path(out).absolute()
    m,entries=load_prepared(prepared)
    new_dir(out)
    from gpt_checkpoint import make_directory,write_event
    pass_dir=make_directory(out/"private-passes")
    if hasattr(provider,"start_journal"):provider.start_journal(out/"api-journal")
    write_json(out/"run.json",{"format":"ueben-gpt-run-1","manifest_sha256":content_hash(m),
                               "chunk_count":len(entries),"score_verified":False})
    try:
        for i,entry in enumerate(entries,1):
            data=private_file(prepared/"crops"/f"{i:04d}.png").read_bytes()
            def checkpoint(event):
                write_event(pass_dir,f"{i:04d}-{event['sequence']:02d}.json",event)
            receipt=route_chunk(entry["spec"],data,provider,allow_astra=allow_astra,checkpoint=checkpoint)
            write_json(out/f"{i:04d}.json",receipt)
            if receipt["status"]!="needs_review":
                return False
        return True
    finally:
        if all(hasattr(provider,k) for k in ("calls","reserved","usage")):
            # Write only into this newly created private run directory.
            write_json(out/"api-usage.json",{"calls":provider.calls,
                "estimated_or_reserved_usd":str(provider.reserved),"requests":provider.usage})

def read_assembled(prepared,run):
    m,entries=load_prepared(prepared); run=Path(run)
    meta=read_json(run/"run.json")
    require(meta=={"format":"ueben-gpt-run-1","manifest_sha256":content_hash(m),
                   "chunk_count":len(entries),"score_verified":False},"Run manifest mismatch")
    combined=[]; boundary={l["lane"]:None for l in m["lanes"]}
    receipts=[]
    for i,entry in enumerate(entries,1):
        rpath=run/f"{i:04d}.json"; r=read_json(rpath)
        spec=entry["spec"]
        require(r.get("format")=="ueben-transcription-routing-1" and r.get("status")=="needs_review" and
                r.get("review_required") is True and r.get("score_verified") is False
                and r.get("source_sha256")==m["source_sha256"] and r.get("crop_sha256")==spec["crop_sha256"]
                and r.get("spec_sha256")==content_hash(spec),"Chunk absent, blocked or bound to a different source")
        raw=r.get("draft")
        require(isinstance(raw,dict),"Missing chunk notation")
        normalized=validate_draft(spec,{"bars":raw.get("bars"),"issues":raw.get("issues")})
        require(normalized==raw,"Chunk notation changed or not normalized")
        # A receipt is not a signature, but exact digest binding prevents
        # accidental editing. Independent agreement is still not score review.
        passes=r.get("passes",[])
        require(isinstance(passes,list) and 2<=len(passes)<=4,"Missing paired transcription checks")
        pair=passes[-2:]
        expected=content_hash(normalized)
        require(all(p.get("structural_ok") is True and p.get("draft_sha256")==expected for p in pair)
                and pair[0].get("model")==pair[1].get("model") in ("gpt-6.2-sol","gpt-6.3-astra"),
                "No matching independent transcription pair")
        require(normalized["tie_in"]==boundary,"Tie disagrees across chunk boundary")
        boundary=normalized["tie_out"]; combined.extend(normalized["bars"])
        receipts.append(digest(rpath))
    require(all(p is None for p in boundary.values()),"Unclosed tie at end of score")
    require([b["bar"] for b in combined]==[b["bar"] for b in m["bars"]],"Assembled score has wrong bar coverage")
    return m,combined,receipts

def add(parent,name,text=None,**attrs):
    child=ET.SubElement(parent,name,{k:str(v) for k,v in attrs.items()})
    if text is not None: child.text=str(text)
    return child

def musicxml_and_mapping(m,bars):
    """Write a normalized linear score, not a reconstruction of page engraving."""
    root=ET.Element("score-partwise",version="4.0")
    add(add(root,"work"),"work-title",m["title"])
    add(add(root,"identification"),"creator",m["composer"],type="composer")
    plist=add(root,"part-list")
    mapping={"title":m["title"],"composer":m["composer"],"bpm":m["bpm"],
             "parts":[],"ignore_lanes":{},"marks":m["marks"],"allow_pickup":False,"allow_short_final":False}
    for l in m["lanes"]:
        pid="P-"+l["lane"]
        add(add(plist,"score-part",id=pid),"part-name",l["label"])
        mapping["parts"].append({"part_id":pid,"staff":"1","voice":"1","part":l["part"],"label":l["label"],"verse":"1"})
        part=add(root,"part",id=pid); last_meter=None
        for i,(bar,target) in enumerate(zip(bars,m["bars"])):
            events=next(x["events"] for x in bar["lanes"] if x["lane"]==l["lane"])
            q=duration(target["quarters_numerator"],target["quarters_denominator"])
            nominal=Fraction(target["beats"]*4,target["beat_type"])
            measure=add(part,"measure",number=bar["bar"])
            if q<nominal and i==0: measure.set("implicit","yes"); mapping["allow_pickup"]=True
            if q<nominal and i==len(bars)-1: mapping["allow_short_final"]=True
            div=1
            for event in events:
                div=math.lcm(div,event["quarters_denominator"])
                require(div<=15360,"Duration divisions too complex for v1 normalized score")
            attrs=add(measure,"attributes")
            add(attrs,"divisions",div)
            meter=(target["beats"],target["beat_type"])
            if meter!=last_meter:
                t=add(attrs,"time"); add(t,"beats",meter[0]); add(t,"beat-type",meter[1]); last_meter=meter
            if i==0:
                # The XML pitches below are concert-pitch, with the reviewed
                # source's octave displacement explicitly applied.
                clef=add(attrs,"clef")
                add(clef,"sign","F" if l["part"].startswith(("T","B")) else "G")
                add(clef,"line",4 if l["part"].startswith(("T","B")) else 2)
            for e in events:
                n=add(measure,"note")
                if e["kind"]=="rest": add(n,"rest")
                else:
                    p=add(n,"pitch"); written=e["pitch"]; add(p,"step",written[0])
                    accidental=written[1:-1]
                    if accidental: add(p,"alter",{"b":-1,"bb":-2,"#":1,"##":2}[accidental])
                    octave=int(written[-1])+l["written_to_sounding_octaves"]
                    require(0<=octave<=8,"Sounding octave outside supported range")
                    add(p,"octave",octave)
                q=Fraction(e["quarters_numerator"],e["quarters_denominator"])
                add(n,"duration",int(q*div))
                for flag in ("stop","start"):
                    if e["tie_"+flag]: add(n,"tie",type=flag)
                add(n,"voice",1)
                if e["tie_start"] or e["tie_stop"]:
                    notation=add(n,"notations")
                    for flag in ("stop","start"):
                        if e["tie_"+flag]: add(notation,"tied",type=flag)
                if e["lyric"] is not None:
                    ly=add(n,"lyric",number=1)
                    if e["syllabic"] is not None: add(ly,"syllabic",e["syllabic"])
                    add(ly,"text",e["lyric"])
    ET.indent(root,space="  ")
    return ET.tostring(root,encoding="utf-8",xml_declaration=True),mapping

def assemble(prepared,run,out):
    os.umask(0o077)
    m,bars,receipts=read_assembled(prepared,run)
    xml,mapping=musicxml_and_mapping(m,bars)
    out=new_dir(Path(out).absolute())
    # Keep a distinct, visibly unreviewed output. The existing score parser
    # revalidates the generated MusicXML before an assembly receipt is written.
    write_bytes(out/"draft.musicxml",xml)
    parsed=score(out/"draft.musicxml",mapping)
    write_json(out/"mapping.json",mapping)
    receipt={"format":"ueben-gpt-assembled-draft-1","source_sha256":m["source_sha256"],
             "manifest_sha256":content_hash(m),"chunk_receipts":receipts,
             "musicxml_sha256":digest(out/"draft.musicxml"),"mapping_sha256":content_hash(mapping),
             "review_required":True,"score_verified":False,"render_permission_confirmed":False,
             "parts":len(parsed["parts"]),"bars":len(parsed["printed_bars"])}
    write_json(out/"draft-receipt.json",receipt)
    return receipt

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("prepare")
    a.add_argument("--source",type=Path,required=True); a.add_argument("--manifest",type=Path,required=True)
    a.add_argument("--out",type=Path,required=True)
    a=sub.add_parser("transcribe")
    a.add_argument("--prepared",type=Path,required=True); a.add_argument("--out",type=Path,required=True)
    a.add_argument("--allow-remote",action="store_true",help="Explicitly allow sending authorised score crops to OpenAI")
    a.add_argument("--budget-usd",required=True); a.add_argument("--max-calls",type=int,required=True)
    a.add_argument("--no-astra",action="store_true")
    a=sub.add_parser("assemble")
    a.add_argument("--prepared",type=Path,required=True); a.add_argument("--run",type=Path,required=True)
    a.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    if args.command=="prepare":
        print(f"Prepared {len(prepare(args.source,args.manifest,args.out))} private source crops")
    elif args.command=="assemble":
        receipt=assemble(args.prepared,args.run,args.out)
        print(f"Draft only: {receipt['parts']} parts, {receipt['bars']} bars; score review required")
    else:
        from gpt_provider import OpenAIProvider
        provider=OpenAIProvider(allow_remote=args.allow_remote,budget_usd=args.budget_usd,max_calls=args.max_calls)
        ok=transcribe(args.prepared,args.out,provider,allow_astra=not args.no_astra)
        if not ok: raise SystemExit("Blocked by transcription discrepancy; review private chunk receipts")
        print("All chunks have matching independent passes; assemble and review before any render")

if __name__=="__main__":
    main()

