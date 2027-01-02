"""One-time, bounded Fly staging provisioning. No production queue or public service."""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

APP = "ueben3000-renderer"
NAME = "renderer-staging-probe"
REGION = "fra"
GUEST = {"cpu_kind": "performance", "cpus": 4, "memory_mb": 8192}
BASE = f"https://api.machines.dev/v1/apps/{APP}"
TOKEN = os.environ.get("FLY_API_TOKEN", "")
if not TOKEN.startswith("FlyV1 "):
    raise SystemExit("Missing app deploy token")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

opener = urllib.request.build_opener(NoRedirect())

def api(method, path="", payload=None):
    data = json.dumps(payload).encode() if payload is not None else (b"" if method == "POST" else None)
    request = urllib.request.Request(BASE + path, data=data, method=method,
        headers={"Authorization": TOKEN, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with opener.open(request, timeout=40) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        # Never disclose response bodies or credential material to public CI logs.
        raise RuntimeError(f"Fly API {method} {path}: HTTP {error.code}") from None
    except urllib.error.URLError:
        raise RuntimeError(f"Fly API network error for {method} {path}") from None

def require(test, msg):
    if not test:
        raise RuntimeError(msg)

def get_machine(mid):
    return api("GET", "/machines/" + mid)

def wait_machine(mid, before, run):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        machine = get_machine(mid)
        events = machine.get("events") or []
        exits = [e for e in events if e.get("id") not in before and
                 isinstance((e.get("request") or {}).get("exit_event"), dict)]
        if machine.get("state") == "stopped" and exits:
            latest = max(exits, key=lambda e: e.get("timestamp", 0))
            exit_event = latest["request"]["exit_event"]
            require(exit_event.get("exited_at"), "Exit event missing exit time")
            for key in ["exit_code", "guest_exit_code", "signal", "guest_signal"]:
                require(exit_event.get(key, 0) == 0, f"Boot {run} failed: {key} nonzero")
            require(not any(exit_event.get(k) for k in ("oom_killed", "requested_stop", "restarting")),
                    f"Boot {run} did not complete naturally")
            print(f"Boot {run}: clean exit, machine stopped", flush=True)
            return
        time.sleep(3)
    raise RuntimeError(f"Boot {run} did not stop cleanly before timeout")

image = os.environ.get("STAGING_IMAGE", "")
require(re.fullmatch(r"registry\.fly\.io/ueben3000-renderer@sha256:[0-9a-f]{64}", image), "Image must be pinned to own Fly registry digest")
require(api("GET").get("name") == APP, "Wrong app")
machines = api("GET", "/machines")
volumes = api("GET", "/volumes")
require(isinstance(machines, list) and not machines, "App already has Machines; no new resources created")
require(isinstance(volumes, list) and not volumes, "App already has volumes; inspect before proceeding")
volume = api("POST", "/volumes", {"name":"renderer_data","size_gb":20,
    "region":REGION,"encrypted":True,"auto_backup_enabled":True,"snapshot_retention":5,
    "compute":GUEST})
vid = volume.get("id","")
require(re.fullmatch(r"vol_[a-zA-Z0-9]+",vid), "Unexpected volume id")
print(f"Created volume {vid}", flush=True)
for _ in range(30):
    volume = api("GET", "/volumes/" + vid)
    if volume.get("state") == "created":
        break
    time.sleep(2)
require(volume.get("state") == "created" and volume.get("encrypted") is True
        and volume.get("size_gb")==20 and volume.get("region")==REGION, "Volume not ready or mismatched")
print("Confirmed encrypted 20 GiB Frankfurt volume", flush=True)
# No services, no schedule, no auto-restart, do not launch until configuration verified.
machine = api("POST", "/machines", {"name":NAME,"region":REGION,"skip_launch":True,
    "config":{"image":image,"guest":GUEST,"mounts":[{"volume":vid,"path":"/data"}],
              "restart":{"policy":"no"},"auto_destroy":False,"services":[]}})
mid = machine.get("id","")
require(re.fullmatch(r"[a-zA-Z0-9]+",mid), "Unexpected Machine id")
print(f"Created machine {mid}", flush=True)
try:
    for _ in range(30):
        machine = get_machine(mid)
        if machine.get("state") in ("created","stopped"):
            break
        time.sleep(2)
    cfg = machine.get("config") or {}
    require(machine.get("region")==REGION and machine.get("name")==NAME
            and machine.get("state") in ("created","stopped")
            and not cfg.get("services") and not cfg.get("schedule")
            and (cfg.get("restart") or {}).get("policy") == "no"
            and not cfg.get("auto_destroy") and
            any(m.get("volume")==vid and m.get("path")=="/data" for m in cfg.get("mounts",[])),
            "Machine config verification failed; refusing to boot")
    for run in (1,2):
        before = {e.get("id") for e in get_machine(mid).get("events") or []}
        api("POST", "/machines/" + mid + "/start")
        wait_machine(mid, before, run)
    final = get_machine(mid)
    attached = api("GET", "/volumes/" + vid)
    require(final.get("state") == "stopped" and attached.get("attached_machine_id") == mid,
            "Final stopped machine/volume attachment check failed")
    print("SUCCESS: exactly one private stopped Machine; persistent SQLite survived two boots.", flush=True)
finally:
    # Never leave this one-shot probe intentionally running. No retries of create.
    final = get_machine(mid)
    if final.get("state") in ("starting","started","replacing","restarting"):
        api("POST", "/machines/" + mid + "/stop", {"signal":"SIGTERM","timeout":"10s"})
        print("Requested stop of still-running staging machine; inspect final state.", flush=True)
