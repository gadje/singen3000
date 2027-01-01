"""Private source and rights stage adapters.

The caller is a trusted local/connected-library or authenticated upload
adapter, not arbitrary client input. The transport must authenticate
ownership/access and attest exact bytes and permitted scope. Drive owner
metadata alone is only a provisional filter, never a permission receipt.
No network fetch is performed here.
"""
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
import re
import sqlite3
from pipeline import GATES, Pipeline, require, ishash, tx, now

MAX_PDF=20*1024*1024

def encoded(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()

def validate_pdf(data):
    require(isinstance(data,bytes) and 20<=len(data)<=MAX_PDF,"Source size unsupported")
    require(re.match(rb"%PDF-[12]\.\d",data[:8]) is not None and b"%%EOF" in data[-2048:],
            "Source must be a supplied, valid PDF container")
    return hashlib.sha256(data).hexdigest()

def inspect_pdf(path):
    # Low-privilege/network-isolated preparer in production. Do not inherit
    # credentials or log PDF metadata/error bodies.
    cmd=shutil.which("pdfinfo")
    require(cmd is not None,"PDF inspector unavailable")
    try:
        r=subprocess.run([cmd,str(path)],env={"PATH":os.defpath,"HOME":str(path.parent),"LC_ALL":"C"},
                         stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=30,check=True)
    except (subprocess.SubprocessError,OSError) as exc:
        raise ValueError("PDF container cannot be read") from exc
    pages=re.search(rb"^Pages:\s*(\d+)\s*$",r.stdout,re.M)
    encrypted=re.search(rb"^Encrypted:\s*no\s*$",r.stdout,re.M)
    require(pages is not None and 1<=int(pages[1])<=100 and encrypted is not None,
            "Unsupported PDF page count or encrypted PDF")
    return int(pages[1])

def validate_origin(origin):
    require(isinstance(origin,dict) and set(origin)=={"provider","locator","version"} and
            origin["provider"] in ("drive","upload","library") and
            all(isinstance(origin[k],str) and 0<len(origin[k])<=512 and
                not any(ord(c)<32 for c in origin[k]) for k in ("locator","version")),"Invalid private origin")
    return origin

def validate_access(p, sha, origin, access_sha):
    a=json.loads(p.artifact(access_sha).read_text())
    require(a=={"format":"ueben-source-access-1","source_sha":sha,"origin":origin,
                "authorized_source":True,"purpose":"private-rehearsal-preparation"},
            "Missing exact authorized source evidence")

def admit(p,data,origin,access_sha,profile_sha,*,published_refresh=False,drive_db=None):
    """Admit bytes already obtained from an authorized library or upload."""
    sha=validate_pdf(data);origin=validate_origin(origin)
    validate_access(p,sha,origin,access_sha)
    if origin["provider"]=="drive":
        require(drive_db is not None,"Drive source requires verified metadata filter")
        # No arbitrary file id may bypass the previously approved owner filter.
        r=drive_db.execute("""SELECT active,classification FROM drive_candidates
                            WHERE file_id=?""",(origin["locator"],)).fetchone()
        require(r is not None and r[0]==1 and r[1].startswith("provisional eligible:"),
                "Drive candidate held or ownership not eligible")
    raw=p.put_artifact(data)
    require(raw==sha,"Content hash differs")
    manifest=p.put_artifact(encoded({"format":"ueben-source-intake-1","source_sha":sha,"origin":origin,
                                    "access_sha":access_sha,"mime":"application/pdf","bytes":len(data)}))
    # No separate mutable queue history: both job creation and the source
    # manifest binding are one transaction. Duplicate bytes can retain
    # another origin but do not reset any completed stages.
    return p.register(sha,profile_sha,published_refresh=published_refresh,intake_sha=manifest)

def source_manifest(p,job):
    row=p.db.execute("""SELECT intake_sha FROM pipeline_intakes WHERE job=?
                       ORDER BY created,intake_sha LIMIT 1""",(job,)).fetchone()
    require(row is not None,"No authorized intake attached")
    m=json.loads(p.artifact(row["intake_sha"]).read_text())
    require(isinstance(m,dict) and set(m)=={"format","source_sha","origin","access_sha","mime","bytes"}
            and m["format"]=="ueben-source-intake-1" and m["mime"]=="application/pdf",
            "Invalid source intake manifest")
    source=p.db.execute("SELECT source_sha FROM pipeline_jobs WHERE id=?",(job,)).fetchone()[0]
    require(source==m["source_sha"],"Source revision differs")
    data=p.artifact(source).read_bytes()
    require(validate_pdf(data)==source and len(data)==m["bytes"],"Source bytes changed")
    validate_origin(m["origin"]);validate_access(p,source,m["origin"],m["access_sha"])
    return row["intake_sha"],m

def do_source(p,claim):
    require(claim["stage"]=="source","Wrong source-stage claim")
    sha,m=source_manifest(p,claim["job"])
    try:pages=inspect_pdf(p.artifact(m["source_sha"]))
    except ValueError:
        evidence=p.put_artifact(encoded({"format":"ueben-review-evidence-1","job":claim["job"],"stage":"source",
            "input_sha":claim["input_sha"],"artifacts":[sha],"reason":"Source PDF container unreadable or unsupported"}))
        return p.hold(claim["job"],"source",claim["token"],evidence)
    inspected=p.put_artifact(encoded({"format":"ueben-source-inspection-1","intake_sha":sha,
                                     "source_sha":m["source_sha"],"page_count":pages}))
    p.complete(claim["job"],"source",claim["token"],{"job":claim["job"],"stage":"source",
        "input_sha":claim["input_sha"],"artifact_sha":inspected,"checks":{k:True for k in GATES["source"]}})
    return None

def attach_rights(p,job,rights_sha):
    """Accept an independently authorized, exact-edition rights decision.

    Never convert an owner match, presence of the PDF, or a filename into
    permission to distribute or send to an AI service.
    """
    r=json.loads(p.artifact(rights_sha).read_text())
    sha=p.db.execute("SELECT source_sha FROM pipeline_jobs WHERE id=?",(job,)).fetchone()
    require(sha is not None and isinstance(r,dict) and set(r)=={"format","source_sha",
            "private_render_permission","allow_remote_transcription","distribution_permission",
            "permission_evidence_sha"} and r["format"]=="ueben-rights-1" and r["source_sha"]==sha[0]
            and all(type(r[k]) is bool for k in ("private_render_permission","allow_remote_transcription",
                                                 "distribution_permission")),"Invalid separate rights decision")
    evidence=json.loads(p.artifact(r["permission_evidence_sha"]).read_text())
    require(evidence=={"format":"ueben-permission-evidence-1","source_sha":sha[0],
                      "private_render_permission":r["private_render_permission"],
                      "allow_remote_transcription":r["allow_remote_transcription"],
                      "distribution_permission":r["distribution_permission"]},
            "Rights scope lacks exact trusted attestation")
    with tx(p.db):
        old=p.db.execute("SELECT rights_sha FROM pipeline_rights WHERE job=?",(job,)).fetchone()
        require(old is None or old["rights_sha"]==rights_sha,"Conflicting rights decision requires explicit review")
        p.db.execute("INSERT OR IGNORE INTO pipeline_rights VALUES(?,?,?)",(job,rights_sha,now()))
    return rights_sha

def do_rights(p,claim):
    require(claim["stage"]=="rights","Wrong rights-stage claim")
    job=claim["job"]
    intake,_=source_manifest(p,job)
    row=p.db.execute("SELECT rights_sha FROM pipeline_rights WHERE job=?",(job,)).fetchone()
    if row:
        sha=attach_rights(p,job,row["rights_sha"])
        r=json.loads(p.artifact(sha).read_text())
        if r["private_render_permission"] is True:
            p.complete(job,"rights",claim["token"],{"job":job,"stage":"rights","input_sha":claim["input_sha"],
                "artifact_sha":sha,"checks":{k:True for k in GATES["rights"]}})
            return None
    evidence=p.put_artifact(encoded({"format":"ueben-review-evidence-1","job":job,"stage":"rights",
        "input_sha":claim["input_sha"],"artifacts":[intake]+([row["rights_sha"]] if row else []),
        "reason":"Independent private rendering permission is missing or denied"}))
    return p.hold(job,"rights",claim["token"],evidence)

def apply_rights_correction(p,review_id,correction_sha):
    """A trusted reviewer submits a source-bound new attestation, not a bypass."""
    row=p.db.execute("SELECT * FROM review_outbox WHERE id=?",(review_id,)).fetchone()
    require(row is not None and row["stage"]=="rights" and row["status"] in ("pending","delivered"),
            "Not an open rights review")
    correction=json.loads(p.artifact(correction_sha).read_text())
    require(isinstance(correction,dict) and correction.get("format")=="ueben-review-correction-1"
            and correction.get("issue_id")==review_id and correction.get("input_sha")==row["input_sha"]
            and correction.get("evidence_sha")==row["evidence_sha"],"Correction scope differs")
    # Denied permission is not silently overridden; a conflicting decision
    # must be reconciled explicitly, not cleared by changing the JSON flag.
    artifact_sha=correction["artifact_sha"]
    decision=json.loads(p.artifact(artifact_sha).read_text())
    # An encrypted reviewer correction can carry the exact permission
    # evidence together with the decision. Foreign artifact hashes alone
    # need not already exist on the worker; never fabricate the attestation.
    if decision.get("format")=="ueben-rights-review-decision-1":
        require(set(decision)=={"format","decision","evidence"},"Malformed rights review bundle")
        attestation=decision["decision"];evidence=decision["evidence"]
        require(isinstance(attestation,dict) and isinstance(evidence,dict) and
                attestation.get("permission_evidence_sha")==hashlib.sha256(encoded(evidence)).hexdigest(),"Permission evidence digest differs")
        p.put_artifact(encoded(evidence))
        artifact_sha=p.put_artifact(encoded(attestation))
    attach_rights(p,row["job"],artifact_sha)
    p.resolve(review_id,correction_sha)
