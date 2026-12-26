"""One private Drive-file retrieval, no API credentials or link logging."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import urllib.parse
import urllib.request

class RestrictedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        parsed=urllib.parse.urlsplit(newurl)
        host=parsed.hostname or ""
        if parsed.scheme!="https" or not (host in ("drive.google.com","drive.usercontent.google.com")
                or host.endswith(".googleusercontent.com")):
            raise RuntimeError("Unexpected source redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def direct_link(share):
    p=urllib.parse.urlsplit(share)
    if p.scheme!="https" or p.hostname!="drive.google.com" or p.username or p.password:
        raise ValueError("Expected HTTPS Google Drive file share link")
    qs=urllib.parse.parse_qs(p.query)
    m=re.fullmatch(r"/file/d/([A-Za-z0-9_-]+)/view/?",p.path)
    fid=m.group(1) if m else qs.get("id",[""])[0] if p.path in ("/open","/uc") else ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,100}",fid):
        raise ValueError("Expected a single Drive file, not folder")
    params={"id":fid,"export":"download","confirm":"t"}
    if "resourcekey" in qs:
        key=qs["resourcekey"][0]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}",key):
            raise ValueError("Invalid resource key")
        params["resourcekey"]=key
    return "https://drive.usercontent.google.com/download?"+urllib.parse.urlencode(params)

def main(scope,dest):
    if any(os.environ.get(k) for k in ("OPENAI_API_KEY","FLY_API_TOKEN","ANTHROPIC_API_KEY")):
        raise SystemExit("Source reader must not receive API or deployment credentials")
    share=os.environ.get("UEBEN_BENCHMARK_SOURCE_URL","")
    if not share:
        raise SystemExit("Missing UEBEN_BENCHMARK_SOURCE_URL repository secret")
    try:
        url=direct_link(share)
        opener=urllib.request.build_opener(RestrictedRedirect())
        with opener.open(url,timeout=60) as response:
            raw=response.read(20*1024*1024+1)
        if not 0<len(raw)<=20*1024*1024 or not raw.startswith(b"%PDF-"):
            raise ValueError("Not a bounded PDF")
        expected=json.loads(scope.read_text())["source_sha256"]
        if hashlib.sha256(raw).hexdigest()!=expected:
            raise ValueError("Source bytes changed")
        os.umask(0o077)
        with dest.open("xb") as f:f.write(raw)
    except Exception:
        raise SystemExit("Drive retrieval or exact source hash verification failed; no model calls") from None
    print("SOURCE_SHA_VERIFIED: exact authorised PDF",flush=True)

if __name__=="__main__":
    main(Path(sys.argv[1]),Path(sys.argv[2]))
