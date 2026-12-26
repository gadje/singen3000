"""One-time private runtime installation and original synthetic probes on Fly."""
import base64
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile

ROOT=Path("/data")
APP=Path("/app")
UID=GID=10001
os.umask(0o077)
# Bounded initial provisioning even if an external download stalls.
signal.alarm(1200)
if os.getuid()!=0 or not os.path.ismount(ROOT) or ROOT.is_symlink():
    raise RuntimeError("Expected attached private /data volume; refusing root filesystem fallback")
os.chown(ROOT,UID,GID)
os.chmod(ROOT,0o700)
os.setgroups([])
os.setgid(GID)
os.setuid(UID)
assert os.geteuid()==UID and os.getegid()==GID
if any(os.environ.get(k) for k in ("FLY_API_TOKEN","OPENAI_API_KEY","GITHUB_TOKEN","GOOGLE_APPLICATION_CREDENTIALS")):
    raise RuntimeError("Unexpected deployment/service credential in worker")
archives=ROOT/"archives"
archives.mkdir(mode=0o700,exist_ok=True)
manifest=json.loads((APP/"runtime/runtime-manifest.json").read_text())
banks=manifest["runtime_sources"]
sizes={"shisa.zip":526448701,"kiiro.zip":114890584,"alex.zip":895149131,"TIGER_DS_v106.zip":550048303}
digests={"shisa.zip":banks["Shisakune Demo 4.5.1"]["archive_sha256"],
         "kiiro.zip":banks["Hikuine Kiiro 1.31"]["archive_sha256"],
         "alex.zip":banks["Alex Floarea [ETERNAL] DS Wave 7"]["archive_sha256"],
         "TIGER_DS_v106.zip":"2d02e8151da6f3367c27fcfb53a45ad2b3299c5dbfa66b7ea8240975f8f47afe"}
def sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def valid(path,size,digest):
    return path.is_file() and not path.is_symlink() and path.stat().st_size==size and sha(path)==digest
def need(test,msg):
    if not test: raise RuntimeError(msg)
def download(url,dest,max_bytes):
    subprocess.run(["curl","--fail","--silent","--show-error","--location","--proto","=https",
         "--proto-redir","=https","--connect-timeout","15","--max-time","300","--max-filesize",str(max_bytes),
         "--output",str(dest),url],check=True,timeout=320,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def cached(name,fetch):
    target=archives/name
    if target.exists():
        need(valid(target,sizes[name],digests[name]),f"Existing archive integrity mismatch: {name}")
        print(f"Already verified: {name}",flush=True)
        return
    part=archives/(name+".partial")
    if part.exists():
        need(part.is_file() and not part.is_symlink(),"Unsafe partial archive")
        part.unlink()
    print(f"Downloading official {name}",flush=True)
    try:
        fetch(part)
        need(valid(part,sizes[name],digests[name]),f"Archive integrity mismatch: {name}")
        part.rename(target)
    finally:
        if part.exists(): part.unlink()
    print(f"Verified size and SHA-256: {name}",flush=True)

def mega_fetch(dest):
    # Public MEGA link from the prior verified runtime's official source manifest.
    from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    url=urllib.parse.urlparse(banks["Hikuine Kiiro 1.31"]["public_release"])
    need(url.scheme=="https" and url.netloc=="mega.nz" and url.path=="/file/NLxSgIIb","Unexpected official link")
    key=base64.urlsafe_b64decode(url.fragment+"="*((-len(url.fragment))%4))
    need(len(key)==32,"Unexpected MEGA key format")
    req=urllib.request.Request("https://g.api.mega.co.nz/cs?id=1",
        data=json.dumps([{"a":"g","g":1,"ssl":1,"p":"NLxSgIIb"}]).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=30) as f: result=json.load(f)[0]
    need(isinstance(result,dict) and result.get("s")==sizes["kiiro.zip"],"MEGA reply size mismatch or download unavailable")
    raw=urllib.parse.urlparse(result.get("g",""))
    print(f"MEGA endpoint scheme: {raw.scheme}; hostname: {raw.hostname}",flush=True)
    need(raw.scheme=="https" and raw.hostname and
         raw.hostname.endswith((".userstorage.mega.co.nz",".userstorage.mega.nz")),"Untrusted MEGA download endpoint")
    aes=bytes(a^b for a,b in zip(key[:16],key[16:]))
    decryptor=Cipher(algorithms.AES(aes),modes.CTR(key[16:24]+bytes(8))).decryptor()
    total=0
    with urllib.request.urlopen(raw.geturl()+"/0-"+str(result["s"]-1),timeout=45) as src, dest.open("xb") as out:
        final_url=urllib.parse.urlparse(src.geturl())
        need(final_url.scheme=="https" and final_url.hostname and final_url.hostname.endswith((".userstorage.mega.co.nz",".userstorage.mega.nz")),"MEGA redirect not trusted")
        while chunk:=src.read(1024*1024):
            total+=len(chunk)
            need(total<=result["s"],"MEGA download exceeds locked size")
            out.write(decryptor.update(chunk))
        out.write(decryptor.finalize())
    need(total==result["s"],"Incomplete MEGA download")

def alex_fetch(dest):
    # Public official Google Drive release; no account or access token.
    try:
        download("https://drive.usercontent.google.com/download?id=1V57Hmbi0ZlRCnqoSX5smT_oGZD0YI8HT&export=download&confirm=t",dest,sizes["alex.zip"])
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
        pass
    if not valid(dest,sizes["alex.zip"],digests["alex.zip"]):
        if dest.exists(): dest.unlink()
        subprocess.run(["gdown","--quiet","--id","1V57Hmbi0ZlRCnqoSX5smT_oGZD0YI8HT","-O",str(dest)],check=True,timeout=400,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

def tiger_fetch(dest):
    outer=archives/"TIGER_DS_v106_PACK.partial"
    if outer.exists():
        need(outer.is_file() and not outer.is_symlink(),"Unsafe TIGER partial")
        outer.unlink()
    try:
        download("https://github.com/spicytigermeat/tiger_diffsinger/releases/download/v106/TIGER_DS_v106_PACK.zip",outer,555302285)
        need(valid(outer,555302285,"b19d498f46f05f58f049ec2ec0ee2b569a01a4fbda41667922d7c773f1196c19"),"TIGER outer archive digest mismatch")
        with zipfile.ZipFile(outer) as z:
            files=[p for p in z.infolist() if Path(p.filename).name=="TIGER_DS_v106.zip" and p.file_size==sizes["TIGER_DS_v106.zip"]]
            need(len(files)==1,"Exact TIGER inner archive not found")
            with z.open(files[0]) as src,dest.open("xb") as out: shutil.copyfileobj(src,out,1024*1024)
    finally:
        if outer.exists(): outer.unlink()

def run(args,timeout):
    subprocess.run(args,cwd=APP,check=True,timeout=timeout)
runtime=ROOT/"runtime"
db=ROOT/"queue.sqlite3"
need(db.is_file() and not db.is_symlink(),"Expected existing empty queue")
with sqlite3.connect(f"file:{db}?mode=ro",uri=True) as conn:
    need(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]==0,"Nonempty queue; refusing staging setup")
with (ROOT/"install.lock").open("a") as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if not (runtime/"models").is_dir():
        need(shutil.disk_usage(ROOT).free>=5*1024**3,"Insufficient space for locked archives and models")
        cached("shisa.zip",lambda p:download(banks["Shisakune Demo 4.5.1"]["source"],p,sizes["shisa.zip"]))
        cached("TIGER_DS_v106.zip",tiger_fetch)
        cached("kiiro.zip",mega_fetch)
        cached("alex.zip",alex_fetch)
        start=time.monotonic()
        run([sys.executable,str(APP/"worker.py"),"--data",str(ROOT),"init","--archives",str(archives)],600)
        print(f"All five locked speaker probes passed (restore and verify: {time.monotonic()-start:.1f}s)",flush=True)
    else:
        start=time.monotonic()
        run([sys.executable,str(APP/"worker.py"),"--data",str(ROOT),"verify"],400)
        print(f"All five locked speaker probes passed (warm verification: {time.monotonic()-start:.1f}s)",flush=True)
    # Exact original two-note fixture from the earlier local validation. No real score.
    probe=ROOT/"runtime-probes"
    probe.mkdir(mode=0o700,exist_ok=True)
    import tempfile
    with tempfile.TemporaryDirectory(dir=probe,prefix="synthetic-") as tmp:
        tmp=Path(tmp)
        job=tmp/"job.json"; job.write_text("{\"schema_version\":1,\"title\":\"Synthetic two-note technical test\",\"source_sha256\":\"c7dc446c29f26fbcdfeb83791acf54b9fe00ad31c1385bb47c5f9f305127b523\",\"musicxml_sha256\":\"c7dc446c29f26fbcdfeb83791acf54b9fe00ad31c1385bb47c5f9f305127b523\",\"review_sha256\":\"4675ad86e41a145ec775d6179e6c384b395aceb1c6c547e3297977701a769b73\",\"player_metadata_sha256\":\"a51a7fcbfdd6c4e8ef746f9b056bc9cd4612d2fcea720e7fbe2855c4688c0156\",\"score_verified\":true,\"render_permission_confirmed\":true,\"reviewed_by\":\"Synthetic test reviewer\",\"sample_rate\":44100,\"hop_size\":512,\"frames_total\":172,\"context_padding_frames\":18,\"parts\":[{\"part\":\"S1\",\"phrases\":[{\"start_frame\":0,\"phonemes\":[\"en/l\",\"en/aa\",\"en/l\",\"en/aa\"],\"durations\":[7,79,7,79],\"f0_runs\":[[86,293.6647679174076],[86,329.6275569128699]],\"language_ids\":[1,1,1,1]}]},{\"part\":\"S2\",\"phrases\":[{\"start_frame\":0,\"phonemes\":[\"en/l\",\"en/aa\",\"en/l\",\"en/aa\"],\"durations\":[7,79,7,79],\"f0_runs\":[[86,293.6647679174076],[86,329.6275569128699]],\"language_ids\":[1,1,1,1]}]},{\"part\":\"A2\",\"phrases\":[{\"start_frame\":0,\"phonemes\":[\"l\",\"aa\",\"l\",\"aa\"],\"durations\":[7,79,7,79],\"f0_runs\":[[86,293.6647679174076],[86,329.6275569128699]],\"language_ids\":null}]},{\"part\":\"T\",\"phrases\":[{\"start_frame\":0,\"phonemes\":[\"en/l\",\"en/aa\",\"en/l\",\"en/aa\"],\"durations\":[7,79,7,79],\"f0_runs\":[[86,146.8323839587038],[86,164.81377845643496]],\"language_ids\":[1,1,1,1]}]},{\"part\":\"B\",\"phrases\":[{\"start_frame\":0,\"phonemes\":[\"en/l\",\"en/aa\",\"en/l\",\"en/aa\"],\"durations\":[7,79,7,79],\"f0_runs\":[[86,146.8323839587038],[86,164.81377845643496]],\"language_ids\":null}]}]}")
        out=tmp/"audio"; out.mkdir()
        start=time.monotonic()
        with (runtime/"queue.lock").open("a") as render_lock:
            fcntl.flock(render_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            subprocess.run([sys.executable,"-I",str(APP/"render_job.py"),str(runtime),str(job),str(out)],
                           check=True,timeout=300,pass_fds=(render_lock.fileno(),))
        report=json.loads((out/"report.json").read_text())
        need(len(report["parts"])==5 and sum(p["checked_sustained_runs"] for p in report["parts"])==10,"Five-stem pitch QA failed")
        print(f"Actual five-stem synthetic render: {time.monotonic()-start:.1f}s; 10 sustained notes checked",flush=True)
        # Original synthetic PDF fixture, never a copyrighted score.
        pdf=tmp/"synthetic.pdf"; pdf.write_bytes(base64.b64decode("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PDwKL0FzY2VudCAxMzg5IC9DYXBIZWlnaHQgNzE0IC9EZXNjZW50IC0zOTggL0ZsYWdzIDQgL0ZvbnRCQm94IFsgLTYzMyAtNzA5IDEzODkgMTY0NSBdIC9Gb250RmlsZTIgNiAwIFIgCiAgL0ZvbnROYW1lIC9BQUFBQUErTm90b011c2ljLVJlZ3VsYXIgL0l0YWxpY0FuZ2xlIDAgL01pc3NpbmdXaWR0aCA2MDAgL1N0ZW1WIDg3IC9UeXBlIC9Gb250RGVzY3JpcHRvcgo+PgplbmRvYmoKOCAwIG9iago8PAovQmFzZUZvbnQgL0FBQUFBQStOb3RvTXVzaWMtUmVndWxhciAvRmlyc3RDaGFyIDAgL0ZvbnREZXNjcmlwdG9yIDcgMCBSIC9MYXN0Q2hhciAxMjcgL05hbWUgL0YyKzAgL1N1YnR5cGUgL1RydWVUeXBlIAogIC9Ub1VuaWNvZGUgNSAwIFIgL1R5cGUgL0ZvbnQgL1dpZHRocyBbIDAgNzExIDAgMCAwIDAgMCAwIDAgMCAKICAwIDAgMCAwIDAgMCAwIDAgMCAwIAogIDAgMCAwIDAgMCAwIDAgMCAwIDAgCiAgMCAwIDI2MCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgCiAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIAogIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCAKICA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgCiAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIAogIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCAKICA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgCiAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIAogIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCAKICA2MDAgNjAwIDYwMCA2MDAgNjAwIDYwMCA2MDAgNjAwIF0KPj4KZW5kb2JqCjkgMCBvYmoKPDwKL1BhZ2VNb2RlIC9Vc2VOb25lIC9QYWdlcyAxMSAwIFIgL1R5cGUgL0NhdGFsb2cKPj4KZW5kb2JqCjEwIDAgb2JqCjw8Ci9BdXRob3IgKGFub255bW91cykgL0NyZWF0aW9uRGF0ZSAoRDoyMDI2MTIyNjExNDYxNCswMScwMCcpIC9DcmVhdG9yIChhbm9ueW1vdXMpIC9LZXl3b3JkcyAoKSAvTW9kRGF0ZSAoRDoyMDI2MTIyNjExNDYxNCswMScwMCcpIC9Qcm9kdWNlciAoUmVwb3J0TGFiIFBERiBMaWJyYXJ5IC0gXChvcGVuc291cmNlXCkpIAogIC9TdWJqZWN0ICh1bnNwZWNpZmllZCkgL1RpdGxlICh1bnRpdGxlZCkgL1RyYXBwZWQgL0ZhbHNlCj4+CmVuZG9iagoxMSAwIG9iago8PAovQ291bnQgMSAvS2lkcyBbIDQgMCBSIF0gL1R5cGUgL1BhZ2VzCj4+CmVuZG9iagoxMiAwIG9iago8PAovRmlsdGVyIFsgL0FTQ0lJODVEZWNvZGUgL0ZsYXRlRGVjb2RlIF0gL0xlbmd0aCAxNDQyCj4+CnN0cmVhbQpHYXRuJTpRSDJNJSlxXTYuPDhzJVdDWixoamdsKHBcQyFmIVd0a3NQaDNULXJbR1FHVkVMcFpRKGleRTowdCgjKDNWQ2xkXiJyTVVocW5DSmg0PUgvbEo/c0FoJmJBRVg0dSpoaCJARmhKJV9NSEhHKy44WFJCWGVwOSNJbj8xNzQrVnVJZjZobkQ0JF5VXjZxW3I3PnJcJWRFYWQ2Q0VWXEVhWkxJN29RKEY4b1BmZTVWbFxHRik3cmQ4MEtDalhUQFFiTE5MZlZKKTppKlRdKFRqWzcwXDBDKz48ZDc6IWRoZ0djW0g1QEsqL2dlPGZTJ1RzW0M+by1xVT4lMV0nWU9FIyhqSE9rXkBYJmlDbztUUlsoU1xkZS5bbmQ/SkVJWV1oPGBoL15iJG1RQiJZNnJFN3VtKm1zQSYwUGwjMTxLPWBWbzQmdC1hRHAnYVdEOy8+TWRtciRvXGFzM05nZjNKMUBhXGJvKWwlaTdwSkY+TysuSG5EOm5KNT1rTTA1PXVbPDg9JVssQlU+QE1yPCpcVDtRYE44PGBxU1ZTL3QxK29VbD8uYEJ0VS5QS1pjcjJXODVIbmJkdGpzXW5XXihiTD9iT0oqMHBtNS1gPlJZbyVtdW5ZVTZpSzonRVtbJzlsbiZjMFNsRTdAUz1VNXJLKGApRTotWnApUytDVCFwIThIbnNkWFJvKGVsW3QvYmJvKzcoWypeJ1NOQW0pZ0UqO00lRzhqVTxsUVZocFwvNTJZTVhZLCojWmBKWi1AQmpZaiw+MkA3UXBtcjgncD9FamVnMiZUUjk0bT9wOTBNQkNtMC1cSyVkXFQwMUtrMTQ0Km8wPmFYRT1sTyxSUEUuaCZfMyc8W05rRldKQGo5aXAlcl5FamxbYW1VO1hoTSIxT1Z0RS5lcDVFIiU5akFxIV9hOmFmOiUqOFAkQGFeQyEwPGddOFc/LEtnRVhGQVcsXj4oaWRXJTNJMk1oNF0hSm4vOlBEPFApVnJfdGtMOSgtXk1JVzUpcjsjYGNSXlMsKzkkKC1YOTlUL2NKMjAsbUYrb0ldcDxWI19kZkxPWyhjIz9lSigrWCUrLVhILTJSUWE+Nko9XVklLmYyY2BzOUZEYiY+aDhjOGgkZVwoY1g+O1FWXiRzX2RQM1MtbGpwcGlLdHI/UG1ERVFOI3JiYl07SEQnajxCKShYQiktdUtUaChGWi5LQFFkViM4QlwtZTcqN1QyXS0/NTVpYj4wP3RxRjMkNC5wSHVTLkBULSJeSVQyWlRoUDchZmo3Z19GPkM4UzJWNmo0WUpDO2VAWCsoIjpkZyNAQk02R2BwKTxVZjg3JU4rRklSPENjOTskM0ZpZl9QI2tvLUp1LWt0bnUwcGwnP1hbRlApVzUpOiQ8X3AqaUE5R1dORGFJQm9DJil0UyhZUiNZZD1lJCJfUmQiJks7K2ktT2YoaFFRQTtnJSYrbTtHPHE/VE45M0dYJilDJDEsUDRrZzwqKzVVdE42dVhAa2pkQTtFPyJEMkAqc1A7dCVkZVdYQCNpZTVfdXFiayxpIjFuY0EqVERER2pOXC1QZVpgTUlzRTlxLCRdJzR1J2RXbzgyUlFjNm9LVVNQUiMsYC9GNUQpOiIhXiJXbl8wZSoiYj5eYUo5YHE4PEYhX2ldTl1OZ2YzSjEvWWxDS2M0cz1jQSo0Sjk9P2YlUClzV0tJaGQ/V1xIPjteN10pXmU/Lj9aRig/JnVJcS9BQFklXmhkV2NXRCI6WXJXdVgjUCRmJFw9JDBFYVstUlpILitfRjYrZjAhKDg0TXRNdD1iXjFPWTBGQzIoVzozWm1SPENpTVdhIlQ8RkYrLyk0WUI8O1wibTxuRTI8RWc8aE46WiM2ZWpvMUBodWVCc0ckKnFGK1IpYlJjOjduSWVEOTU5LUMxVzN+PmVuZHN0cmVhbQplbmRvYmoKeHJlZgowIDEzCjAwMDAwMDAwMDAgNjU1MzUgZiAKMDAwMDAwMDA2MSAwMDAwMCBuIAowMDAwMDAwMTE0IDAwMDAwIG4gCjAwMDAwMDAyMjEgMDAwMDAgbiAKMDAwMDAwMDMzMyAwMDAwMCBuIAowMDAwMDAwNTI4IDAwMDAwIG4gCjAwMDAwMDEyODggMDAwMDAgbiAKMDAwMDAwMjY5MiAwMDAwMCBuIAowMDAwMDAyOTE5IDAwMDAwIG4gCjAwMDAwMDM1ODYgMDAwMDAgbiAKMDAwMDAwMzY1NSAwMDAwMCBuIAowMDAwMDAzOTE3IDAwMDAwIG4gCjAwMDAwMDM5NzcgMDAwMDAgbiAKdHJhaWxlcgo8PAovSUQgCls8MDU0MWFhNjFkMTI2ZjQ3OTFiMWU4ZWMxNDViZDFmMTk+PDA1NDFhYTYxZDEyNmY0NzkxYjFlOGVjMTQ1YmQxZjE5Pl0KJSBSZXBvcnRMYWIgZ2VuZXJhdGVkIFBERiBkb2N1bWVudCAtLSBkaWdlc3QgKG9wZW5zb3VyY2UpCgovSW5mbyAxMCAwIFIKL1Jvb3QgOSAwIFIKL1NpemUgMTMKPj4Kc3RhcnR4cmVmCjU1MTEKJSVFT0YK"))
        start=time.monotonic()
        run([sys.executable,str(APP/"omr_draft.py"),str(pdf),"--out",str(tmp/"omr"),"--audiveris","/opt/audiveris/bin/Audiveris"],180)
        receipt=json.loads((tmp/"omr"/"omr-draft.json").read_text())
        need(receipt["review_required"] is True and len(receipt["exports"])==1,"Audiveris draft not verified")
        print(f"Audiveris 5.11.0: synthetic PDF exported unreviewed MusicXML in {time.monotonic()-start:.1f}s",flush=True)
    free=shutil.disk_usage(ROOT).free/(1024**3)
    print(f"RUNTIME_READY: five voices, actual sustained pitch checks, Audiveris draft; {free:.2f} GiB free",flush=True)
