"""Whitelist a reproducible code-only Fly controller image context."""
import hashlib,json,os,shutil,sys
from pathlib import Path
from pipeline import require

ROOT=Path(__file__).resolve().parent
FILES=tuple('''fly_production_boot.py fly_budget_audit.py production_controller.py budget_bridge.py budget_policy.py hosted_services.py cutover_guard.py ingress_controller.py scheduled_intake.py upload_intake_client.py member_visibility_client.py member_visibility.py pipeline_publish.py source_register_client.py publish_revision.py review_recovery.py review_recovery_client.py stage_executor.py novel_nopaid_probe.py paid_trial_probe.py paid_trial_key.py fly_novel_source_probe.py legacy_preview_probe.py stage_services.py pipeline.py pipeline_runner.py
pipeline_intake.py pipeline_notation.py pipeline_compile.py pipeline_display.py performance_timing.py
pipeline_native.py pipeline_pcm.py held_context_repair.py preview_client.py preview_browser.py
review_client.py review_exchange.py history_bootstrap.py drive_intake.py drive_preview.py
drive_source.py drive_identity.py drive_authorized_inventory.py fly_drive_authorized_probe.py drive-requirements.txt gpt_score.py gpt_notation.py gpt_checkpoint.py gpt_provider.py
gpt_layout.py gpt_real_benchmark.py gpt_real_resume.py localized_review.py
worker.py smoke_job.py job_format.py render_job.py native_render.py native_repair.py repair_job.py repair_d3.py native_context_repair.py context_repair_job.py
score_xml.py score_prepare.py package_player.py package_split.py publish_split.py
validate_player.mjs validate_split.mjs
runtime/runtime-manifest.json runtime/preferences.json runtime/synthesis-quality.json
runtime/d3_native.py runtime/native_variance.py runtime/native_integrity.py
runtime/rest_cleanup.py runtime/renderer.py runtime/restore.py runtime/verify.py
runtime/requirements.txt site-source/package.json site-source/worker/pieces.js
site-source/worker/queue.js site-integration/package.json
site-integration/worker/pieces.js site-integration/worker/hosted-policy.js site-integration/worker/queue.js site-integration/worker/split-storage.js stage_image_probe.py'''.split())

def build(destination):
    destination=Path(destination);require(not destination.exists() or destination.is_dir() and not destination.is_symlink() and not any(destination.iterdir()),'Expected empty context directory')
    destination.mkdir(parents=True,exist_ok=True)
    records={};code=destination/'code';code.mkdir()
    for name in FILES:
        src=ROOT/name;require(src.is_file() and src.resolve()==src.absolute() and not src.is_symlink(),'Missing or unsafe source code')
        raw=src.read_bytes();require(len(raw)<2*1024*1024,'Unexpected large project file')
        target=code/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
        records[name]=hashlib.sha256(raw).hexdigest()
    shutil.copyfile(ROOT/'Dockerfile.stage-controller',destination/'Dockerfile')
    records['Dockerfile']=hashlib.sha256((destination/'Dockerfile').read_bytes()).hexdigest()
    return records

if __name__=='__main__':
    os.umask(0o077);require(len(sys.argv)==2,'Expected isolated context path')
    records=build(Path(sys.argv[1]));print('STAGE_CONTEXT_CODE_ONLY:',len(records),'files; manifest SHA256',hashlib.sha256(json.dumps(records,sort_keys=True).encode()).hexdigest())
