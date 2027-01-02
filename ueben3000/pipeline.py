"""Private durable orchestration ledger; adapters validate actual music and execute effects.

This module performs no API calls, rendering, notifications or publication. It
provides transactional fencing, dependency gates, checkpoints and a review
outbox for trusted local service adapters. A valid receipt is not a substitute
for the corresponding adapter's semantic validation.
"""
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
import uuid

HEX = re.compile(r"[0-9a-f]{64}\Z")
# Layout and rights can proceed independently; display and compilation can
# proceed independently once a complete score has passed verification.
DAG = {
    "source": (),
    "rights": ("source",),
    "layout": ("source",),
    "transcribe": ("layout", "rights"),
    "verify": ("transcribe",),
    "compile": ("verify",),
    "display": ("verify", "layout"),
    "render": ("compile",),
    "audio_qa": ("compile", "render"),
    "package": ("display", "audio_qa"),
    "stage_player": ("package",),
    "publish": ("stage_player", "rights"),
    "live_verify": ("publish",),
}
GATES = {
    "source": {"source_hash", "authorized_source"},
    "rights": {"private_render_permission","processing_scope"},
    "layout": {"page_system_staff_bar_map"},
    "transcribe": {"complete_draft", "cost_journal"},
    "verify": {"independent_readings", "complete_note_lyric_tie_grid", "no_unresolved_flags"},
    "compile": {"performance_grid", "voice_and_phonemes", "pinned_profile"},
    "display": {"source_bound_images", "bar_alignment"},
    "render": {"pinned_native_runtime", "all_expected_stems"},
    "audio_qa": {"all_stems_aligned", "pitch_timing_energy", "short_notes_and_connections", "no_unresolved_flags"},
    "package": {"exact_assets", "decoded_audio", "player_schema"},
    "stage_player": {"private_access", "playback_controls", "package_identity"},
    "publish": {"distribution_permission", "atomic_revision_receipt"},
    "live_verify": {"live_revision", "private_access", "asset_hashes"},
}

class BudgetInsufficient(ValueError):
    """Worst-case reservation refused before generation; no external effect."""

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()

def ishash(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None

def now():
    return time.time()

@contextlib.contextmanager
def tx(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.rollback()
        raise
    else:
        db.commit()

class Pipeline:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(not self.root.is_symlink(), "Unsafe pipeline root")
        path = self.root / "pipeline.sqlite3"
        require(not path.is_symlink(), "Unsafe ledger path")
        self.db = sqlite3.connect(path, timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS pipeline_jobs(
            id TEXT PRIMARY KEY, source_sha TEXT NOT NULL, profile_sha TEXT NOT NULL,
            priority INTEGER NOT NULL, created REAL NOT NULL,
            UNIQUE(source_sha,profile_sha));
        CREATE TABLE IF NOT EXISTS adapter_inputs(job TEXT NOT NULL REFERENCES pipeline_jobs(id),stage TEXT NOT NULL,inputs TEXT NOT NULL,PRIMARY KEY(job,stage));
        CREATE TABLE IF NOT EXISTS pipeline_admissions(
            job TEXT PRIMARY KEY REFERENCES pipeline_jobs(id), source_sha TEXT NOT NULL,
            admitted REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS admission_time ON pipeline_admissions(admitted,source_sha);
        CREATE TABLE IF NOT EXISTS pipeline_intakes(
            job TEXT NOT NULL REFERENCES pipeline_jobs(id), intake_sha TEXT NOT NULL,
            created REAL NOT NULL, PRIMARY KEY(job,intake_sha));
        CREATE TABLE IF NOT EXISTS pipeline_rights(
            job TEXT PRIMARY KEY REFERENCES pipeline_jobs(id), rights_sha TEXT NOT NULL,
            created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS pipeline_stage(
            job TEXT NOT NULL REFERENCES pipeline_jobs(id), stage TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('pending','running','held','reconcile','done')),
            attempt INTEGER NOT NULL DEFAULT 0, token TEXT, expires REAL,
            input_sha TEXT, receipt TEXT, receipt_sha TEXT, correction_sha TEXT,
            PRIMARY KEY(job,stage));
        CREATE TABLE IF NOT EXISTS review_outbox(
            id TEXT PRIMARY KEY, job TEXT NOT NULL, stage TEXT NOT NULL,
            input_sha TEXT NOT NULL, evidence_sha TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('pending','delivered','resolved')),
            created REAL NOT NULL, delivery_receipt TEXT, correction_sha TEXT,
            FOREIGN KEY(job,stage) REFERENCES pipeline_stage(job,stage));
        CREATE TABLE IF NOT EXISTS api_budget(
            month TEXT PRIMARY KEY, monthly_micros INTEGER NOT NULL,
            default_score_micros INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS api_reservation(
            request_key TEXT PRIMARY KEY, job TEXT NOT NULL, stage TEXT NOT NULL,
            source_sha TEXT NOT NULL, month TEXT NOT NULL REFERENCES api_budget(month),
            maximum_micros INTEGER NOT NULL, actual_micros INTEGER, response_sha TEXT,
            created REAL NOT NULL, settled REAL,
            FOREIGN KEY(job,stage) REFERENCES pipeline_stage(job,stage));
        CREATE TABLE IF NOT EXISTS api_external_receipts(
            ledger_scope_sha TEXT PRIMARY KEY, receipt_sha TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS api_external_reservations(
            request_key TEXT PRIMARY KEY, ledger_scope_sha TEXT NOT NULL REFERENCES api_external_receipts(ledger_scope_sha),
            source_sha TEXT NOT NULL, month TEXT NOT NULL, maximum_micros INTEGER NOT NULL,
            actual_micros INTEGER, response_sha TEXT);
        CREATE TABLE IF NOT EXISTS pipeline_events(
            seq INTEGER PRIMARY KEY, job TEXT NOT NULL, stage TEXT,
            kind TEXT NOT NULL, time REAL NOT NULL, detail TEXT);
        """)

    def close(self):
        self.db.close()

    def event(self, job, stage, kind, detail=None):
        self.db.execute("INSERT INTO pipeline_events(job,stage,kind,time,detail) VALUES(?,?,?,?,?)",
                        (job, stage, kind, now(), detail))

    def register(self, source_sha, profile_sha, *, published_refresh=False, intake_sha=None):
        require(ishash(source_sha) and ishash(profile_sha) and type(published_refresh) is bool,
                "Invalid source/profile revision")
        job = digest({"source": source_sha, "profile": profile_sha})
        if intake_sha is not None:self.artifact(intake_sha)
        with tx(self.db):
            row = self.db.execute("SELECT id FROM pipeline_jobs WHERE id=?", (job,)).fetchone()
            if row:
                if published_refresh:
                    self.db.execute("UPDATE pipeline_jobs SET priority=0 WHERE id=?",(job,))
                if intake_sha is not None:
                    self.db.execute("INSERT OR IGNORE INTO pipeline_intakes VALUES(?,?,?)",(job,intake_sha,now()))
                return job, False
            conflict=self.db.execute("""SELECT 1 FROM pipeline_jobs p JOIN pipeline_stage s ON s.job=p.id
                WHERE p.source_sha=? AND s.state!='done' LIMIT 1""",(source_sha,)).fetchone()
            require(conflict is None,"Another revision of this source is unfinished")
            self.db.execute("INSERT INTO pipeline_jobs VALUES(?,?,?,?,?)",
                            (job, source_sha, profile_sha, 0 if published_refresh else 1, now()))
            self.db.executemany("INSERT INTO pipeline_stage(job,stage,state) VALUES(?,?,'pending')",
                                [(job, stage) for stage in DAG])
            if intake_sha is not None:
                self.db.execute("INSERT INTO pipeline_intakes VALUES(?,?,?)",(job,intake_sha,now()))
            self.event(job, None, "registered")
        return job, True

    def stage(self, job, stage):
        require(stage in DAG and ishash(job), "Unknown stage or job")
        row = self.db.execute("SELECT * FROM pipeline_stage WHERE job=? AND stage=?", (job, stage)).fetchone()
        require(row is not None, "Missing stage")
        return row

    def input_digest(self, job, stage, row):
        r = self.db.execute("SELECT source_sha,profile_sha FROM pipeline_jobs WHERE id=?", (job,)).fetchone()
        deps = {}
        for dep in DAG[stage]:
            d = self.stage(job, dep)
            require(d["state"] == "done" and ishash(d["receipt_sha"]), "Prerequisite incomplete")
            receipt=json.loads(d["receipt"])
            require(digest(receipt)==d["receipt_sha"],"Prerequisite receipt mismatch")
            self.artifact(receipt["artifact_sha"])
            deps[dep] = d["receipt_sha"]
        scope={"job":job,"source":r["source_sha"],"profile":r["profile_sha"],
               "stage":stage,"dependencies":deps,"correction":row["correction_sha"]}
        inputs=self.db.execute("SELECT inputs FROM adapter_inputs WHERE job=? AND stage=?",(job,stage)).fetchone()
        if inputs is not None:
            values=json.loads(inputs["inputs"]);require(isinstance(values,dict),"Invalid adapter inputs")
            for h in values.values():self.artifact(h)
            scope["adapter_inputs"]=values
        return digest(scope)

    def claim(self, *, lease_seconds=600, stages=None, scheduled=False, job_ids=None):
        require(type(lease_seconds) is int and 10 <= lease_seconds <= 7200, "Invalid lease")
        require(type(scheduled) is bool,"Invalid scheduled admission flag")
        allowed = set(DAG if stages is None else stages)
        require(allowed <= set(DAG), "Unknown adapter")
        require(job_ids is None or isinstance(job_ids,(set,list,tuple)) and all(ishash(j) for j in job_ids),"Invalid exact job selector")
        selected=None if job_ids is None else set(job_ids)
        with tx(self.db):
            jobs=self.db.execute("SELECT id,source_sha FROM pipeline_jobs ORDER BY priority,created,id").fetchall()
            for j in jobs:
                job=j["id"]
                if selected is not None and job not in selected:continue
                for stage in DAG:
                    if stage not in allowed: continue
                    row=self.stage(job,stage)
                    if row["state"]!="pending": continue
                    if any(self.stage(job,d)["state"]!="done" for d in DAG[stage]): continue
                    # At most one active revision of the same original source.
                    # Separate stages of this job may run independently.
                    conflict=self.db.execute("""SELECT 1 FROM pipeline_stage s
                        JOIN pipeline_jobs p ON p.id=s.job
                        WHERE p.source_sha=(SELECT source_sha FROM pipeline_jobs WHERE id=?)
                        AND p.id!=? AND s.state IN ('running','reconcile','held') LIMIT 1""",(job,job)).fetchone()
                    if conflict: continue
                    if scheduled and not self.db.execute("SELECT 1 FROM pipeline_admissions WHERE job=?",(job,)).fetchone():
                        # Rolling window counts distinct source hashes, not stages,
                        # retries or completed concurrent voices. Both the quota
                        # reservation and the first fenced claim commit together.
                        current=now();cutoff=current-5*3600
                        prior=self.db.execute("SELECT 1 FROM pipeline_admissions WHERE source_sha=? AND admitted>?",(j["source_sha"],cutoff)).fetchone()
                        count=self.db.execute("SELECT COUNT(DISTINCT source_sha) FROM pipeline_admissions WHERE admitted>?",(cutoff,)).fetchone()[0]
                        if not prior and count>=2:continue
                        self.db.execute("INSERT INTO pipeline_admissions VALUES(?,?,?)",(job,j["source_sha"],current))
                    inp=self.input_digest(job,stage,row)
                    token=uuid.uuid4().hex; expiry=now()+lease_seconds
                    self.db.execute("""UPDATE pipeline_stage SET state='running',attempt=attempt+1,
                        token=?,expires=?,input_sha=? WHERE job=? AND stage=?""",(token,expiry,inp,job,stage))
                    self.event(job,stage,"claimed")
                    return {"job":job,"stage":stage,"token":token,"input_sha":inp,"expires":expiry,
                            "attempt":row["attempt"]+1,"correction_sha":row["correction_sha"]}
        return None

    def owned(self, job, stage, token, *, reconcile=False):
        row=self.stage(job,stage)
        require(row["token"]==token and isinstance(token,str) and row["state"]==("reconcile" if reconcile else "running"),"Stale stage owner")
        if not reconcile: require(row["expires"]>=now(),"Expired stage lease")
        return row

    def heartbeat(self, job, stage, token, lease_seconds=600):
        require(type(lease_seconds) is int and 10<=lease_seconds<=7200,"Invalid lease")
        with tx(self.db):
            self.owned(job,stage,token)
            self.db.execute("UPDATE pipeline_stage SET expires=? WHERE job=? AND stage=?",(now()+lease_seconds,job,stage))

    def put_artifact(self, data):
        require(isinstance(data,bytes) and 0<len(data)<=128*1024*1024,"Invalid bounded artifact")
        directory=self.root/"artifacts"
        directory.mkdir(mode=0o700,exist_ok=True)
        require(not directory.is_symlink(),"Unsafe artifact directory")
        sha=hashlib.sha256(data).hexdigest()
        dest=directory/sha
        if not dest.exists():
            fd,name=tempfile.mkstemp(prefix=".checkpoint-",dir=directory)
            try:
                with os.fdopen(fd,"wb") as stream:
                    stream.write(data);stream.flush();os.fsync(stream.fileno())
                try:
                    os.link(name,dest,follow_symlinks=False)
                except FileExistsError:
                    pass
                dfd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                try:os.fsync(dfd)
                finally:os.close(dfd)
            finally:os.unlink(name)
        self.artifact(sha)
        return sha

    def artifact(self, sha):
        require(ishash(sha),"Invalid artifact digest")
        directory=self.root/"artifacts"
        require(directory.is_dir() and not directory.is_symlink(),"Missing private artifact directory")
        file=directory/sha
        require(file.is_file() and not file.is_symlink(),"Missing immutable artifact")
        with os.fdopen(os.open(file,os.O_RDONLY|os.O_NOFOLLOW),"rb") as f:
            require(hashlib.file_digest(f,"sha256").hexdigest()==sha,"Artifact checksum mismatch")
        return file

    def complete(self, job, stage, token, receipt, *, reconciled=False):
        # Trusted stage adapters must actually perform these checks. This
        # validates evidence identity and never supplies fake success flags.
        require(isinstance(receipt,dict) and set(receipt)=={"job","stage","input_sha","artifact_sha","checks"}
                and receipt["job"]==job and receipt["stage"]==stage
                and isinstance(receipt["checks"],dict) and set(receipt["checks"])==GATES[stage]
                and all(v is True for v in receipt["checks"].values()),"Missing required stage checks")
        with tx(self.db):
            row=self.owned(job,stage,token,reconcile=reconciled)
            require(receipt["input_sha"]==row["input_sha"]==self.input_digest(job,stage,row),"Receipt inputs differ")
            self.artifact(receipt["artifact_sha"])
            self.db.execute("""UPDATE pipeline_stage SET state='done',receipt=?,receipt_sha=?,
                token=NULL,expires=NULL WHERE job=? AND stage=?""",
                (json.dumps(receipt,sort_keys=True),digest(receipt),job,stage))
            self.event(job,stage,"completed",digest(receipt))

    def hold(self, job, stage, token, evidence_sha):
        self.artifact(evidence_sha)
        with tx(self.db):
            row=self.owned(job,stage,token)
            evidence=json.loads(self.artifact(evidence_sha).read_text())
            require(isinstance(evidence,dict) and set(evidence)=={"format","job","stage","input_sha","artifacts","reason"}
                    and evidence["format"]=="ueben-review-evidence-1" and evidence["job"]==job
                    and evidence["stage"]==stage and evidence["input_sha"]==row["input_sha"]
                    and isinstance(evidence["reason"],str) and 0<len(evidence["reason"])<=512
                    and isinstance(evidence["artifacts"],list) and 1<=len(evidence["artifacts"])<=100
                    and all(ishash(h) for h in evidence["artifacts"]),"Review evidence scope differs")
            for h in evidence["artifacts"]:self.artifact(h)
            issue=digest({"job":job,"stage":stage,"input":row["input_sha"],"evidence":evidence_sha})
            # Same input/evidence cannot silently reopen a resolved issue or
            # produce another notification. An actual correction changes input.
            old=self.db.execute("SELECT status FROM review_outbox WHERE id=?",(issue,)).fetchone()
            require(old is None or old["status"]!="resolved","Unchanged resolved review issue")
            self.db.execute("""INSERT OR IGNORE INTO review_outbox
                (id,job,stage,input_sha,evidence_sha,status,created) VALUES(?,?,?,?,?,'pending',?)""",
                (issue,job,stage,row["input_sha"],evidence_sha,now()))
            self.db.execute("UPDATE pipeline_stage SET state='held',token=NULL,expires=NULL WHERE job=? AND stage=?",(job,stage))
            self.event(job,stage,"held",issue)
        return issue

    def pending_reviews(self):
        return [dict(r) for r in self.db.execute("SELECT id,job,stage,input_sha,evidence_sha FROM review_outbox WHERE status='pending' ORDER BY created,id")]

    def acknowledge_review(self, issue, delivery_receipt):
        require(ishash(issue) and ishash(delivery_receipt),"Invalid review receipt")
        with tx(self.db):
            row=self.db.execute("SELECT status,delivery_receipt FROM review_outbox WHERE id=?",(issue,)).fetchone()
            require(row is not None,"Missing review")
            if row["status"]=="delivered":
                require(row["delivery_receipt"]==delivery_receipt,"Review already delivered");return
            require(row["status"]=="pending","Review no longer pending")
            self.db.execute("UPDATE review_outbox SET status='delivered',delivery_receipt=? WHERE id=?",(delivery_receipt,issue))

    def resolve(self, issue, correction_sha):
        # A correction is input for validation, not automatic QA approval.
        self.artifact(correction_sha)
        with tx(self.db):
            r=self.db.execute("SELECT * FROM review_outbox WHERE id=?",(issue,)).fetchone()
            require(r is not None and r["status"] in ("pending","delivered"),"Review not open")
            row=self.stage(r["job"],r["stage"])
            require(row["state"]=="held" and row["input_sha"]==r["input_sha"] and correction_sha!=r["evidence_sha"],"Stale or unchanged correction")
            correction=json.loads(self.artifact(correction_sha).read_text())
            require(isinstance(correction,dict) and set(correction)=={"format","issue_id","input_sha","evidence_sha","artifact_sha"}
                    and correction["format"]=="ueben-review-correction-1" and correction["issue_id"]==issue
                    and correction["input_sha"]==r["input_sha"] and correction["evidence_sha"]==r["evidence_sha"]
                    and ishash(correction["artifact_sha"]),"Correction does not match review evidence")
            self.artifact(correction["artifact_sha"])
            self.db.execute("UPDATE review_outbox SET status='resolved',correction_sha=? WHERE id=?",(correction_sha,issue))
            self.db.execute("UPDATE pipeline_stage SET state='pending',correction_sha=?,input_sha=NULL WHERE job=? AND stage=?",(correction_sha,r["job"],r["stage"]))
            self.event(r["job"],r["stage"],"correction",issue)

    def expire(self):
        # Never assume expiration proves absence of an external effect.
        with tx(self.db):
            rows=self.db.execute("SELECT job,stage FROM pipeline_stage WHERE state='running' AND expires<?",(now(),)).fetchall()
            for r in rows:
                self.db.execute("UPDATE pipeline_stage SET state='reconcile' WHERE job=? AND stage=?",(r["job"],r["stage"]))
                self.event(r["job"],r["stage"],"reconcile_required")
        return len(rows)

    def retry(self, job, stage, token, reconciliation_sha):
        # An authorized adapter attests process is dead and no paid request or
        # publish effect was admitted. Side-effect reconciliation is explicit.
        self.artifact(reconciliation_sha)
        with tx(self.db):
            row=self.owned(job,stage,token,reconcile=True)
            require(row["attempt"]<2,"Retry limit reached; review required")
            proof=json.loads(self.artifact(reconciliation_sha).read_text())
            require(proof=={"job":job,"stage":stage,"input_sha":row["input_sha"],"token":token,
                            "worker_stopped":True,"effect_absent":True},"Missing exact reconciliation proof")
            self.db.execute("UPDATE pipeline_stage SET state='pending',token=NULL,expires=NULL,input_sha=NULL WHERE job=? AND stage=?",(job,stage))
            self.event(job,stage,"retry_authorized",reconciliation_sha)


    def set_budget(self, month, monthly_micros, score_micros):
        # Explicit trusted-admin policy only. The provider/account ceiling by
        # itself does not authorize spending. Amounts are integer USD micros.
        require(isinstance(month,str) and re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])",month) is not None
                and type(monthly_micros) is int and type(score_micros) is int
                and 0<=score_micros<=monthly_micros<=100_000_000,"Invalid explicit budget")
        with tx(self.db):
            self.db.execute("""INSERT INTO api_budget VALUES(?,?,?)
                ON CONFLICT(month) DO UPDATE SET monthly_micros=excluded.monthly_micros,
                default_score_micros=excluded.default_score_micros""",(month,monthly_micros,score_micros))

    def require_paid_rights(self,job):
        r=self.stage(job,"rights")
        require(r["state"]=="done" and ishash(r["receipt_sha"]),"Rights gate incomplete")
        receipt=json.loads(r["receipt"])
        require(digest(receipt)==r["receipt_sha"],"Rights receipt mismatch")
        scope=json.loads(self.artifact(receipt["artifact_sha"]).read_text())
        source=self.db.execute("SELECT source_sha FROM pipeline_jobs WHERE id=?",(job,)).fetchone()[0]
        require(isinstance(scope,dict) and scope.get("format")=="ueben-rights-1"
                and scope.get("source_sha")==source and scope.get("private_render_permission") is True
                and scope.get("allow_remote_transcription") is True,"Remote transcription not authorized for this source")

    def _api_spending(self, month, source):
        external="SELECT COALESCE(actual_micros,maximum_micros) AS amount,month,source_sha FROM api_external_reservations"
        local="SELECT COALESCE(actual_micros,maximum_micros) AS amount,month,source_sha FROM api_reservation"
        union=local+" UNION ALL "+external
        spent=self.db.execute("SELECT COALESCE(SUM(amount),0) FROM ("+union+") WHERE month=?",(month,)).fetchone()[0]
        per_score=self.db.execute("SELECT COALESCE(SUM(amount),0) FROM ("+union+") WHERE source_sha=?",(source,)).fetchone()[0]
        return spent,per_score
    def _api_request_seen(self,request_key):
        return self.db.execute("SELECT 1 FROM api_reservation WHERE request_key=? UNION ALL SELECT 1 FROM api_external_reservations WHERE request_key=?",(request_key,request_key)).fetchone() is not None

    def api_preflight(self, job, stage, token, request_key, source_sha):
        # Before even sending private input to the provider's token counter.
        require(stage in {"layout","transcribe","verify"} and ishash(request_key) and ishash(source_sha),"Invalid paid scope")
        month=datetime.datetime.fromtimestamp(now(),datetime.timezone.utc).strftime("%Y-%m")
        with tx(self.db):
            self.owned(job,stage,token)
            source=self.db.execute("SELECT source_sha FROM pipeline_jobs WHERE id=?",(job,)).fetchone()[0]
            require(source==source_sha,"Paid source differs from registered source")
            self.require_paid_rights(job)
            policy=self.db.execute("SELECT * FROM api_budget WHERE month=?",(month,)).fetchone()
            require(policy is not None and policy["monthly_micros"]>0 and policy["default_score_micros"]>0,
                    "No authorized application budget this month")
            require(not self._api_request_seen(request_key),
                    "Request already reserved; retrieve or reconcile instead of replaying")
            spent,score=self._api_spending(month,source)
            if spent>=policy["monthly_micros"] or score>=policy["default_score_micros"]:
                raise BudgetInsufficient("Budget insufficient")

    def reserve_api(self, job, stage, token, request_key, maximum_micros):
        # The adapter derives request_key from immutable source/crop hashes,
        # exact model, independent pass and request parameters, not a random
        # retry ID. Commit this transaction BEFORE dispatch to the API.
        require(stage in {"layout","transcribe","verify"} and ishash(request_key) and
                type(maximum_micros) is int and 0<maximum_micros<=100_000_000,"Invalid paid request")
        month=datetime.datetime.fromtimestamp(now(),datetime.timezone.utc).strftime("%Y-%m")
        with tx(self.db):
            self.owned(job,stage,token)
            self.require_paid_rights(job)
            source=self.db.execute("SELECT source_sha FROM pipeline_jobs WHERE id=?",(job,)).fetchone()[0]
            policy=self.db.execute("SELECT * FROM api_budget WHERE month=?",(month,)).fetchone()
            require(policy is not None,"No authorized application budget this month")
            require(not self._api_request_seen(request_key),
                    "Request already reserved; reconcile, never replay")
            spent,score=self._api_spending(month,source)
            if spent+maximum_micros>policy["monthly_micros"] or score+maximum_micros>policy["default_score_micros"]:
                raise BudgetInsufficient("Budget insufficient")
            self.db.execute("INSERT INTO api_reservation VALUES(?,?,?,?,?,?,NULL,NULL,?,NULL)",
                            (request_key,job,stage,source,month,maximum_micros,now()))
            self.event(job,stage,"api_reserved",request_key)

    def record_api_response(self, request_key, response_sha):
        # Link raw provider response to the reservation before parsing. This
        # permits recovery after response receipt but before notation checkpoint.
        self.artifact(response_sha)
        with tx(self.db):
            row=self.db.execute("SELECT response_sha FROM api_reservation WHERE request_key=?",(request_key,)).fetchone()
            require(row is not None,"Unknown reservation")
            require(row["response_sha"] in (None,response_sha),"Conflicting response")
            self.db.execute("UPDATE api_reservation SET response_sha=? WHERE request_key=?",(response_sha,request_key))

    def settle_api(self, request_key, actual_micros, response_sha=None):
        # Call only on a verified provider usage receipt. On ambiguity leave
        # the full reservation untouched. An unexpectedly higher invoice is
        # recorded rather than hidden and further requests will be constrained.
        require(ishash(request_key) and type(actual_micros) is int and 0<=actual_micros<=100_000_000,
                "Invalid verified cost")
        if response_sha is not None:self.artifact(response_sha)
        with tx(self.db):
            r=self.db.execute("SELECT * FROM api_reservation WHERE request_key=?",(request_key,)).fetchone()
            require(r is not None,"Unknown reservation")
            require(r["response_sha"] in (None,response_sha),"Response receipt differs")
            if r["actual_micros"] is not None:
                require(r["actual_micros"]==actual_micros and r["response_sha"]==response_sha,"Conflicting actual usage");return
            self.db.execute("UPDATE api_reservation SET actual_micros=?,response_sha=?,settled=? WHERE request_key=?",
                            (actual_micros,response_sha,now(),request_key))
            self.event(r["job"],r["stage"],"api_settled",request_key)
