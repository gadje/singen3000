# Üben3000 — standalone renderer (migration phases 1–2)

This directory separates the expensive DiffSinger inference step from ChatGPT and from the public choir website. The **offline, private worker** renders explicitly reviewed phoneme/timing/pitch inputs. Phase 2 adds local Audiveris draft extraction, reviewed MusicXML preparation, an approved-render packager and a proposed protected Site integration. The worker does not fetch scores, infer missing score material, publish anything or run on a schedule. The publication client is a separate, explicit operator action, with an offline validation default; the proposed queued route has not been deployed. The existing website and publication workflow remain authoritative until a deliberate cutover.

**Current agreed design:** see [End-to-end pipeline](PIPELINE.md) for the private durable controller, Dot-first review escalation, source-bound evidence and production acceptance gates. Earlier milestone descriptions below are historical. The new controller and provider-ledger binding have offline tests; no production cutover.

## What was recovered

The existing Python 3.12 acoustic/vocoder engine and restoration/verification scripts are copied byte-for-byte from the 26 December 2026 runtime recovery. The lock includes model, config, embedding and archive fingerprints. The legacy acoustic renderer is not changed. Its inference subprocess sets seccomp restrictions before importing ONNX Runtime, disables telemetry, and requires explicit per-token language IDs when a voice supports languages. The original security posture and speaker assignments are retained.

| Part | Undivided | First divisi | Second divisi |
| --- | --- | --- | --- |
| Soprano | Shisakune Symphonic | Shisakune Symphonic | Shisakune Smooth |
| Alto | Shisakune Smooth | Shisakune Symphonic | TIGER Disco |
| Tenor | Kiiro Soft | Kiiro Soft | Alex Floarea Awaken |
| Bass | Alex Floarea Awaken | Kiiro Soft | Alex Floarea Awaken |

Use the exact four bank releases in `runtime/runtime-manifest.json`: Shisakune Demo 4.5.1, TIGER DS v106, Hikuine Kiiro 1.31, Alex Floarea [ETERNAL] DS Wave 7. Obtain them through the respective authorised sources, check licence conditions, and retain packages privately. There are **no models or scores in this repository**. In the recovered environment, models occupy approximately 2.3 GiB; archives are about 2.0 GiB. Keep at least 6 GiB free for restoration; provision extra working/output/backup space separately (10 GB is the chosen staging volume capacity; monitor actual full-piece usage).

`site-source/` contains the selected, reusable application source from the current Site checkout, excluding all score-specific pages and musical/audio/image assets, Site identity, generated keys/manifests, data and platform-specific build scaffolding. See its README. This snapshot is not the independent working frontend yet.

## Run locally (Linux, Python 3.12)

The legacy seccomp confinement requires Linux with libseccomp2. On macOS, use a Linux container/VM; do not disable the confinement to make it work.

```sh
cd ueben3000
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r runtime/requirements.txt
umask 077
export UEBEN_DATA=/absolute/path/to/private-render-data
python worker.py init --archives "$UEBEN_DATA/archives"
python worker.py verify-native
```

The archive directory must contain the reviewed exact packages named `shisa.zip`, `kiiro.zip`, `alex.zip`, and the inner `TIGER_DS_v106.zip`. `init` verifies the archive digests, extracts into a fresh private runtime and runs actual synthesis probes. It refuses to overwrite an existing models directory. `verify` reruns the fingerprints and all five speaker probes. Never edit the installed source or model files in place; a future upgrade needs a versioned migration.

### Synthetic smoke test

```sh
python -m unittest discover -s tests -v
python smoke_job.py > "$UEBEN_DATA/smoke.json"
python worker.py enqueue "$UEBEN_DATA/smoke.json"
python worker.py run --limit 1
python worker.py list
```

This generates an original two-note `la-la` technical probe, not any choir piece. A successful job produces separately aligned 44.1 kHz mono PCM WAV tracks, hashes and a report in a private `outputs/` directory. It ends in **Needs review**, not Published. The worker tests output count, exact sample alignment, voice identity, checksums and non-silent/finite inference. The output is scaled down only if necessary to avoid clipping. Listening and comparison against a verified score remain mandatory for actual rehearsal assets.

### Queue operation

```sh
python worker.py enqueue /private/path/reviewed-job.json
python worker.py list
python worker.py run --limit 2
python worker.py retry JOB_ID
# ONLY after comparing the audio against the verified source and checking it:
python worker.py approve JOB_ID
```

`enqueue` takes **reviewed model-ready syllables with note grids**, not a PDF, MusicXML file or the original Site's player JSON. The new [score workflow](SCORE_WORKFLOW.md) generates these from reviewed MusicXML; [job format](JOB_FORMAT.md) documents the lower-level contract. Queue and output data stay under `UEBEN_DATA`. Identical input is deduplicated; a second active revision for the same source hash is refused. A single worker holds an exclusive lock; `run` performs fresh model verification before taking up to two queued jobs, oldest first. Failed/interrupted jobs require explicit retry. Existing outputs are never overwritten by a retry. Approval does not grant distribution rights and does not publish. No cost-incurring perpetual worker or automation has been set up by this branch.

For a local read-only overview:

```sh
python dashboard.py --data "$UEBEN_DATA"
```

Open `http://127.0.0.1:8765` on the same machine. The dashboard binds to loopback only. Do not turn it into a public HTTP service or expose queue data on GitHub Pages. For a remotely deployed worker, use a private admin channel and separately design authenticated operations; the remote dashboard is not deployed in phase 1.

## Fly.io staging plan

The Dockerfile contains only code and dependencies and runs as an unprivileged user. Use the example Fly configuration as a starting point for a **private** machine, not a public website. The image defaults to listing the queue; explicitly invoke `run` to render. Set the private volume mounted at `/data` to be writable by UID/GID 10001, provision the authorised model archives through a private transfer, and initialise once. Keep the volume and validate backups. A one-shot machine should stop after its job and not be restarted automatically; make sure no Fly public service is attached. Benchmark RAM and CPU on an actual Fly machine before choosing capacity or enabling wake-on-queue. The private Fly runtime and volume passed real five-speaker inference, pitch verification and synthetic Audiveris export. Full-piece timing, resource profiling and transcription accuracy remain to be tested.

Keep the current protected ChatGPT Site and its R2/D1 storage in service. No storage migration or duplicate public library is necessary in this phase. The Site accepts its own reviewed `Singen3000-1` player payload containing score images, timings and per-voice MP3s; standalone WAVs alone are not a ready-to-publish payload. Phase 2 packages them with exact source-bound metadata and checked score images; see [score workflow](SCORE_WORKFLOW.md). The current score-upload endpoint uses per-job credentials; never copy them to GitHub or disable verification. The live queue has not been imported or altered.

## Remaining migration gates

1. Transcription/phoneme preparation: local Audiveris draft extraction and reviewed fixed-tempo MusicXML adapter are implemented and tested on synthetic material. Extend or manually normalise unsupported notation (ornaments, repeats, variable tempo and complicated syllabification). Original previous score-specific transcriptions are deliberately not committed. Human review and confirmed permissions are required.
2. Player packaging passed the existing validator using real synthetic DiffSinger stems. The proposed queue publication bridge also passed simulated access, deduplication and recovery tests. Review and test that bridge on an isolated Site before adopting it in production. Honour existing access, publication and review flags; do not switch the scheduler or move private audio storage until verified.
3. Test Fly container build, private volume, cold/warm inference cost, resource requirements, queue backup/recovery. Connect a private admin API/dashboard only after authentication, authorisation and network controls are tested.
4. Test with an authorised score end to end; compare against the existing player and get explicit publication approval. Do not migrate live queue or switch scheduler until that verification passes. Preserve current two-pieces-per-five-hours policy until the owner changes it.
5. Decide separately whether to migrate the frontend from Sites. Code-only source snapshot is intentionally not a production replacement. Keep protected score/audio assets private and never store tokens, model weights, queue data or private payloads in Git history.

## Phase 1 verification record (26 December 2026)

- Recovered source checkout: Site commit `b0809e0d95cfcb40ae91101b172d622868f3a551`, fetched with TLS certificate verification enabled.
- Restored the original pinned Python dependency versions and reused the installed, hash-verified model directory for a separate test queue. No old work was resumed.
- Fresh run: 58 fingerprints matched; five isolated speaker-specific synthesis probes passed, with distinct outputs and pitch checks (roughly 294/329 Hz upper, 147/165 Hz lower).
- Actual standalone worker: one synthetic five-part job, five WAVs each 105472 samples (about 2.39 seconds), all report/output checks passed. State `Needs review`. About 42 seconds wall time including all fresh verification probes on the existing Linux executor; this is **not** a full-piece or Fly capacity benchmark.
- 12 unit tests passed (validation, approval gate, deduplication, persistence, retry, exclusivity and installed code integrity). Read-only dashboard HTML smoke test passed.
- No production music rendered, published or modified. Fly container deployment and end-to-end Site publication not yet verified.

## Fly staging verification (26 December 2026)

- Dedicated app `ueben3000-renderer`, Frankfurt (`fra`), 4 performance CPUs, 8 GiB RAM. No public services, no schedule, restart policy `no`.
- Replaced the initially provisioned empty 20 GiB test volume with one encrypted 10 GiB volume, `renderer_data` (`vol_v3907wmeo823lmxv`), mounted at `/data` on Machine `80e6299b172778`.
- Both boots exited successfully; the second boot checked the same persistent empty SQLite queue and probe marker. The old test machine was removed and its 20 GiB volume deletion requested; final resource list contained one active 10 GiB volume and one stopped Machine. [Verification run](https://github.com/gadje/singen3000/actions/runs/51941742002).
- The private runtime image now contains code, dependencies and Audiveris 5.11.0 (including GTK required even in batch mode), but no voicebank weights or scores. The four exact locked model archives are installed on the encrypted volume, fetched directly from their official HTTPS release URLs with size and SHA-256 verification. The MEGA request explicitly requests HTTPS; neither certificates nor integrity checks were disabled.
- [Successful runtime validation](https://github.com/gadje/singen3000/actions/runs/51943998087): all five isolated speaker-specific probes passed on a fresh boot (40.5 s verification); the original synthetic five-stem inference took 10.3 s, all ten sustained pitches verified. Audiveris exported one unreviewed MusicXML draft from an original synthetic PDF (15.2 s); this is an export smoke test, not a transcription-quality benchmark. The volume had 5.07 GiB free and the machine stopped successfully without OOM or restart. The current image is `registry.fly.io/ueben3000-renderer@sha256:eb9bcda45cbb988aed5ea03493b21789f021c26322ccd82f71e9171d960b06b7`.
- The production Site, queue, timetable and stored scores are still untouched. No API key, credential or model archive was committed. Benchmark a representative SATB score and verify the review gate before enabling a real queue or publication bridge.

## GPT-first integration checkpoint (26 December 2026)

- Audiveris remains installed only as optional corroboration. Earlier real-score benchmarks established that it is not reliable as the unattended primary transcriber; use GPT-first source-bound chunks, independent checks and fail-closed review (see [score workflow](SCORE_WORKFLOW.md)).
- [Private Fly GPT handoff test](https://github.com/gadje/singen3000/actions/runs/51996844987) passed. 22 offline tests in the image; actual original two-note PDF-to-mocked-GPT-to-MusicXML-to-verified-phones-to-five-DiffSinger-stems, ten sustained-note checks, 10.3 s synthesis. Code-only staging image: `registry.fly.io/ueben3000-renderer@sha256:8b38356b9259c5c738aff2d4db85e5a3888e44851e41c21dd0ed19793f85bb7f`. Same 10 GiB volume, queue still empty, machine stopped. This is a technical test image, not the production service. No live API call or actual choir score rendered.
- Five additional local tests cover the opt-in paired GPT page-layout proposal (27 GPT tests total); model vision/accuracy and budget still need an actual API test. Source scope and complete musical review remain mandatory. No production queue, assets, Site or schedule changed.

- **Funded live model trials**: [Astra-escalation test](https://github.com/gadje/singen3000/actions/runs/52004676388) passed all 22 pitch/timing events, 21 lyrics, 2 ties and 1 rest; the paired Sol layout read the correct bar grid. After constraining pitch syntax, [Sol-only retest](https://github.com/gadje/singen3000/actions/runs/52005084546) matched all original reference events twice with no Astra calls. Estimated combined API cost $0.238174. All 28 GPT regression tests now pass locally. These results concern a small original synthetic engraving, not a representative full choir score. Next: test a supplied authorised real score, maintain review gates and only then consider a deliberate production cutover. No live Site, queue, schedule or stored score changed.

## Scheduled-render persistence incident (27 December 2026)

The existing ChatGPT scheduler repeatedly reported that the verified DiffSinger runtime and exclusive lock were unavailable. Its jobs inherit an environment rather than targeting a known persistent renderer. A fresh cloud workspace inspection found neither the previous runtime paths nor the previous shared cache, and no visible rendering process. A missing runtime/lock is not an active lock holder; do not create an alternate lock or start another worker to bypass it. Reinstalling the model packages on transient workspaces is not a lasting fix.

The persistent Fly staging volume has already passed the legacy five-speaker verification above. The next production gate is to connect the approved D3 native duration/pitch/variance implementation (all five configured voices, model-specific inputs, score-aware rest handling) to the actual worker entry point and run five-speaker offline smoke tests from a cold boot on the same persistent volume. Reboot and demonstrate queue/lock/output retention, including safe recovery when a process is interrupted and exclusion when a real worker owns the lock. After the reviewed-source end-to-end render and private publication integration have been verified, switch the scheduler to the durable worker only with the approved cutover. No public raw assets, score/model files, credentials, or queue records in Git; keep existing Sites deployment intact until then. Preserve the two-distinct-pieces-per-five-hours policy. Until runtime readiness changes, the legacy schedule should perform only a quiet preflight (no repeated blocker notices, no costly rebuild or score-queue processing on an unavailable runtime).

## Frontend hosting target (owner request, 27 December 2026)

After verified renderer/backend migration, host the Üben3000 practice-room frontend on GitHub Pages as a `/practiceroom/` subpath of the choir's existing website, preserving its public homepage and navigation. The repository is `gadje/singen3000`; with the default GitHub project-site domain, the intended route is `https://gadje.github.io/singen3000/practiceroom/`. Confirm the actual configured Pages origin/custom domain before cutover, and support relative/base-path-aware assets and deep links.

GitHub Pages is static only. Publish the generic UI/build output, not raw or plaintext score/audio assets, model packages, secrets, credentials, queue records, or password-verification material. Serve the private catalogue/player payloads, authenticated music and uploads via a protected backend with actual server-side authorization. Use a narrowly scoped HTTPS origin policy, secure session design for cross-origin requests, rate limiting, and preserve the existing password gate and upload/admin distinction. The current gate's relative `/unlock`, `/pieces` and queue/upload routes need a safe backend-origin adapter; do not simply copy current worker or encrypted/private asset storage into the public Pages build. Preserve rehearsal controls, score/audio permissions, existing live site and render schedule until private access, authenticated/unauthenticated behavior, mobile playback, score and stem integrity, upload permissions, and direct links work end to end. Build/test this frontend after the durable approved native render worker is verified; do not point live DNS, enable Pages, or replace existing links prematurely.

## Public choir website redesign (future, 27 December 2026)

Owner requested two design directions based on the existing public Singen3000 homepage and a complete legal footer. Private mockups explore a warm concert-poster aesthetic and a dark editorial aesthetic, retaining the existing logo, authorised choir photography, colour family, and public sections (About, concerts/events, join, gallery, contact), plus a prominent Practice Room link. Choose the visual direction with the owner before changing the live page. Replace placeholder content, fictitious sample concerts, broken/repeated image references and nonfunctional enquiry controls with verified current content and correctly routed forms. Preserve the existing choir homepage and member access during the practice-room migration.

Make a clearly identifiable, permanently accessible German Impressum, Datenschutzerklärung and image credits from the footer of every relevant page, including the practice room. The existing public listing identifies Singen3000 e.V., Vereinsregister Amtsgericht Charlottenburg, VR 41795. Confirm current official registered service address, all authorised representatives and the joint-representation rule directly from the current register or owner-confirmed association records, plus the official association contact address, applicable identification numbers (only if required) and any relevant editorial responsibility before publication. Verify applicable § 5 DDG and § 18 MStV, and write the privacy notice for the actual deployed services, international transfers where applicable, enquiry data and member login/uploads/hosting; do not copy a generic privacy notice or expose internal bank/tax data or private personal contact data. Keep legal text and photos in the chosen actual publishing source, not a duplicate production site. No live changes were requested before mockup selection and migration verification.

**Selected direction (27 December 2026):** The owner chose concept A, the warm Berlin concert-poster layout: cream paper, dark forest/teal typography, mauve and yellow panels, original choir photograph and logo, concise navigation and a Practice Room action. Work on the short homepage copy and verified Verein/legal content together with the owner before any live publication. Keep the existing public site unchanged until explicit approval of the wording and final verified design. The existing public Pages site is confirmed at `https://gadje.github.io/singen3000/`; the planned Practice Room is its `/practiceroom/` subpath.


## Native worker integration checkpoint (28 December 2026)

The approved 27 December native-D3/variance pipeline is wired into the actual
v2 job schema, reviewed MusicXML adapter, worker, offline child and report
acceptance. Legacy fixed-pitch/fixed-consonant v1 inputs are blocked from
enqueue, real rendering, approval and packaging; they remain parseable as
historical records. Native English-model syllables require explicit phonemes,
nucleus and contiguous note grids; non-English or unresolved syllable review
fails closed. All loaded native duration, pitch and variance graph files are
checked against the retained, SHA-locked source archives on the private volume,
in addition to the prior acoustic/vocoder lock. The old renderer.py and its
fingerprint remain unchanged and continue to install seccomp before ONNX import.
The queue run preflight now tests all five native speaker configurations before
claiming a real job, and inherits the actual worker and render lock in the
child. Interrupted-row reconciliation checks the actual render lock before
changing state. No additional downloads, new voicebanks, public music or paid
GPT inference are needed.

The local regression suite and mocked predictor tests exercise the real D3
math and worker child/report routing; they are not real model inference or
proof of sound quality. A private, real all-five-voice staging smoke on the
existing volume remains a separate acceptance gate before the live scheduler
can be switched. Keep that gate, reviewed-score and authorised publication
checks intact; no production cutover yet.

## Reviewed full-score acceptance staging (28 December 2026)

The private native staging probe succeeded on the existing encrypted 10 GiB
Fly volume: five exact voice configurations, ten sustained-note checks,
102-second guest verification, and a clean stopped Machine. No GPT API usage
or production change occurred.

The next gated acceptance job reuses the already-reviewed complete supplied
score checkpoint (932 notes, eight voice lanes, 52 bars) and exact saved
syllable dictionary. Canonical v2 note grids are checked against the prior
transcription, with no new model transcription. The one-time compressed job
is transferred as the repository secret `UEBEN_NATIVE_TEST_JOB` into the
existing private Fly Machine using its authenticated API, never via Git or
public logs. The actual worker verifies all native voice graphs, acquires
its normal locks, renders at most one job, stores a persistent review state,
then produces a reviewer-encrypted export of the exact WAV stems and report.
The staging runner checks the ciphertext hash, returns only the encrypted
review envelope and aggregate QA counts, removes the temporary file mounting
configuration and leaves the Machine stopped. No API/provider credentials
are passed to the guest. The example workflow is activated only after the
owner installs the one-time input secret; remove the secret after the test.

Sustained-note failures now retain the complete candidate in `Needs review`
with explicit note indices, instead of losing already synthesized material.
The strict QA/approval/packaging path still rejects any sustained flags.
The actual output must be independently compared with the score and earlier
approved render; review the private real-score package and protected access
bridge before any publication or production scheduler cutover. No live
player or queue has been changed by this preparation.

The private prior-player transport preflight independently matched all 932
pitch/part events and all 52 printed bars against the supplied checkpoint
(timing difference below one microsecond) and recovered 12 unchanged score
system PNGs. The same source-bound metadata is now adapted to the original
`Singen3000-1` player format only after checking every quantised note and bar.
A local real-data preflight with the *prior approved* audio at 64 kbps mono
produced a 19.27 MB package under the existing 22 MiB limit, passed the existing
validator and all seven isolated protected-publish tests. This is not a new
render or a production publication. For larger scores or retaining the current
96 kbps audio, separate authenticated audio objects are preferable; do not
silently lower production quality merely to fit the monolithic upload limit.


## Targeted phoneme-transition review (31 December 2026)

The manual protected-site refresh confirmed that score-bound native inference
can produce a complete candidate whose late consonant transitions trigger
strict pitch checks. Preserve the initial candidate and raw flags. The review
workflow should support narrowly targeted re-synthesis using the same locked
voice, native duration and pitch graphs, full supported variance predictions,
and unchanged D3 pitch restraint. Bound only excessive native consonant
allocation for an explicitly reviewed affected syllable, retain every phone
and the exact note grid, and splice in complete neighboring syllable context
with a smooth matched-level crossfade and existing score-aware rest cleanup.
Accept a candidate only when the full-stem independent checks improve without
introducing any new flags; keep strict approval blocked until all unresolved
flags are addressed. Reviewed non-English lyrics may be represented by an
explicitly checked mapping to the supported English-model phoneme inventory;
this is not automatic language support or permission to infer missing lyrics.
This review workflow is a migration follow-up, not a change to the already
approved native worker profile or the pending private Fly acceptance gate.
No score, lyrics, rendered audio, private input, or report belongs in Git.


### 2026-12-31 real-score acceptance result (private)

The first full Fly real-score run completed in 1,229.7 seconds of guest rendering, returned eight exact 44.1 kHz mono stems and the complete 932-note QA report over encrypted SFTP, and restored the private machine to stopped, code-only configuration. The actual candidate passed structural/hash/voice/timeline validation, but the normal approval/packaging gate correctly rejected the 63 flagged sustained notes. No live queue or publication occurred.

Review of the encrypted candidate found central expected-pitch evidence for 54 of the 63 strict two-window flags. Importantly, the same newer strict verifier flags 59 notes in the previously approved local reference (44 overlapping flags), so the verifier's treatment of unvoiced phone transitions must be reconciled with the earlier central-window and contextual checks; do not lower or remove a gate merely to pass. The genuinely defective sustained-hum case on TIGER Disco is a known model behavior: nine flagged notes have no valid tested pitch window, and several late humming intervals are 23–63 dB quieter than the previous verified approved render. The earlier production render uses the same-bank closed /uw/ vowel, 950 Hz low-pass, approximately 0.041 RMS hum level, short overlapping native contexts, and a checked crossfade. This repair was not integrated into the remote worker. Port that general, model-specific repair (only explicitly reviewed wordless hum, never arbitrary lyric phones), then targeted bounded native consonant-duration repairs for genuine transition failures. Preserve every reviewed pitch/time interval and the native model settings. Retain the original candidate, verify a strict reduction in flags with no previously valid notes lost, and keep unresolved cases in Needs review. Reuse the already-rendered candidate rather than repeat a full score render. No paid transcription or live release is required for this repair.

The scheduled Drive source configuration is a separate migration requirement: store the folder ID privately (e.g. GitHub Actions secret `UEBEN_DRIVE_FOLDER_ID`, provisioned securely into Fly runtime), keep the contributor filter for George's files only and map the existing priority/deduplication/review rules. The end-to-end render acceptance does not exercise Drive ingestion or GPT transcription. Do not store an actual score, folder ID, credentials, or queue records in this public repository.

### Drive intake acceptance (read-only before enabling)

A folder ID secret is only a locator, not Drive authentication or proof of who added a file. Use a separate least-privilege read-only identity; confirm the folder type and whether the identity can see the relevant creation, copy or move events. [Drive file metadata](https://developers.google.com/workspace/drive/api/reference/rest/v3/files) owner and last-modified-user fields do not establish addition, and [Shared Drive items](https://developers.google.com/workspace/drive/api/guides/shared-drives-diffs) do not have individual owners. [Drive Activity](https://developers.google.com/workspace/drive/activity/v2) may provide actor and action evidence, but missing, anonymous or inaccessible events are not proof.

Before enabling ingestion, run a metadata-only dry run against the intended folder and existing queue: verify a known owner-added item, a known collaborator-added item, ambiguous provenance and a duplicate/unchanged item. Hold ambiguous entries and shortcuts for review. Where addition history cannot be verified, use a small explicitly reviewed file-ID/content-hash allowlist or a dedicated drop folder writable only by the intended contributor; do not broaden permissions or guess from ownership. Bind approved content to a verified hash, detect revisions independently of the filename, and preserve the published-first priority and current two-distinct-pieces-per-five-hours policy. The preview must not download score content, enqueue jobs, call transcription APIs or publish. Do not expose folder IDs, identities, credentials, or queue records in Git.

Retire the one-time reviewed-render input secret only once the retained private candidate and inputs suffice for the targeted repair and publishing test. Leave reusable deployment and future Drive secrets intact.


### Repair retained review candidates

Run `python worker.py repair JOB_ID` for a `Needs review` candidate. The worker takes the same exclusive locks, checks the original PCM and model fingerprints, re-synthesizes only flagged reviewed contexts and preserves the original output. For TIGER Disco, isolated reviewed `/m/` humming may use the approved same-bank closed `/uw/` treatment with a 950 Hz low-pass, approximately 0.041 RMS, bounded overlapping windows and smooth crossfades. For other consonant transitions it tries only bounded native consonant allocation with original phones and exact pitch/time grid. The full-stem strict QA must strictly improve without any new flagged note; non-improving candidates are discarded. The repair-only native class is checked against the installed source plus the narrow opt-in cap before inference. No full render, score edits, API calls or approval are implicit. The updated row remains `Needs review`; approval and packaging retain the strict gate. The one-off Fly acceptance workflow uses the retained existing job and encrypted export only, without the prior input secret.


### Bounded parallel-render benchmark (future)

Benchmark one reviewed score using serial voice synthesis versus two concurrent voice processes with explicitly limited ONNX intra-op threads (e.g. 2 per process on the existing four performance CPUs). Compare wall-clock render time, actual CPU utilization, peak resident memory against 8 GiB, and all score/PCM QA and native model reports. Each child retains the network-denied native runtime and exact approved settings; no change to diffusion steps, pitch, variance or sound quality. Keep one score exclusively locked at a time; limit concurrency to voices within this score, keep outputs isolated and collect all successful stems in deterministic part order. Never approve a partial result. Do not start overlapping Fly jobs while repair acceptance is running, or change machine size/paid infrastructure without a demonstrated benefit. Adopt concurrency only if the measured test beats serial without additional quality flags or resource failures; retain serial as fallback.


### Split 96 kbps automated publication bridge (private test)

`package_split.py` produces a source-bound metadata/score manifest and one exact checked 96 kbps MP3 per voice, only from an explicitly Approved local job, and independently compares every rounded note/bar frame. `publish_split.py` validates the receipt and hashes offline; `--publish` uses a separately scoped `UEBEN_PUBLISH_SECRET` and exact queue job capability `UEBEN_SCORE_JOB_KEY` at configured `UEBEN_PUBLISH_ORIGIN`. No choir password or general upload session is needed. The staged `/render-publish` route claims a queue row, writes immutable per-part objects, verifies all hashes, and only then finalizes the exact package. The protected member route streams compatible legacy JSON at full quality without the former monolithic 22 MiB upload cap; it hides split players until the queue is Published. Interrupted finalization recovers only identical content, and status receipts prevent duplicate publication. Existing legacy players and upload gate remain unchanged. No production route or secrets deployed. Synthetic isolated Miniflare D1/R2 and HTTP test used eight full-length 96 kbps MP3 stems (legacy reconstructed payload 26,375,926 bytes), checked every audio SHA, unauthorized access, incomplete and interrupted finalization, and idempotent retry; all tests passed. Real approved candidate and isolated hosted staging tests remain before cutover.

### Migration dependencies / parallel work

Native quality repair, split publication bridge, Drive metadata intake, and transcription verification are independent development lanes. A private mock publish test needs neither the Fly repair result nor Drive ingestion. Actual approved-score publication needs a fully verified render and verified source binding, plus staging access. Drive metadata preview must not download or transcribe. The normal schedule cutover requires all four lanes to pass and explicit production approval. Frontend GitHub Pages design can progress before cutover, but live migration requires protected storage, authentication and working server/publishing paths. The two-voice rendering benchmark may be designed independently, but must wait for the existing exclusive Fly machine to become idle and a quality-stable baseline before using it. Keep a single active Fly machine job.


### Drive metadata preview implementation

`drive_preview.py` reads only folder HTML metadata from the existing public archive and nested folders. It takes `UEBEN_DRIVE_FOLDER_ID` and `UEBEN_DRIVE_OWNER_IDS` privately; optional prior manifest identifies exact previously published IDs, duplicate editions flagged for review, supplements and previously screened candidates. Default is review-only and explicitly labels the lack of addition-actor proof. `--owner-proxy` is an explicit choice after owner approval, not a proof of uploader identity or automatic enqueue. New IDs and uncertain provenance remain in review; a separate ingestion step must verify authorized source content and its SHA, rights, changed versions and duplicate records before transcription. The preview never fetches score bytes, authenticates to Drive, writes a queue row or publishes. It has safe test fixtures for nested folders, unknown ownership, duplicate publication and schema failure. Run `python drive_preview.py --history /private/prior-manifest.json --out /private/preview.json`; keep IDs, actual preview and source records private.


### Retained-candidate repair acceptance result

The first targeted Fly repair passed infrastructure and reduced 63 sustained review flags to one in 427.5 seconds with all eight tracks, exact hashes and no newly flagged notes. All TIGER Disco flags are gone; comparison of the late humming against the independently approved private reference confirmed the previously near-inaudible intervals recovered by up to 63.5 dB. The last flagged lower-voice note has a correctly pitched central vowel but an excessive anticipatory consonant from the next contiguous syllable; the older approved reference exhibits the same strict-window flag. Repair now also handles a single-vowel target when the next contiguous syllable has an onset consonant: narrow native duration cap, original phone inventory and pitch grid preserved. The final targeted acceptance selects only strict improvement, retains both previous candidates, and does not approve or publish.


**Owner decision (31 December 2026):** retain the existing ownership proxy rather than a separate drop folder. Run metadata preview with `--owner-proxy` after provisioning the exact private owner identifiers and folder ID. Newly encountered files with the same verified owner match are provisional candidates, with metadata title collisions held for edition review; ownership is the agreed selection rule, not proof of uploader identity. Continue source/hash, score permission, deduplication and review checks before any transcription. Fresh read-only preview after this decision found 36 provisional candidates and 5 held owned PDFs, excluding 5 other/unknown-owner PDFs. No score bytes or queue changes made.


### Deferred extended vocal techniques

After the core render, protected publishing and archive intake gates are further along, audition a dedicated whisper profile and one or more shout profiles. Do not change the ordinary SATB assignments or apply these profiles automatically to lyrics or dynamics. A sung whisper-like colour is not necessarily a genuinely unvoiced whisper, and loud singing is not necessarily rhythmic shouting; compare on short original syllables first. Candidates include existing native voicing/breathiness controls in the approved voicebank set and stronger/softer voice colours (only with exact installed speaker availability, creator terms and audition approval). The reviewed event schema must distinguish pitched, unpitched whisper/shout/spoken techniques, timing and dynamics; unpitched material needs phoneme/coverage/timing and audible/noise/clipping QA rather than a false pitch requirement, while pitched notes retain the strict existing pitch test. Indeterminate passages require reviewed conductor realization. Do not add a protected score or invent missing notation, and keep extended profiles opt-in and separate from the current migration critical path.


### Final native repair and split-publish acceptance (31 December 2026)

Final targeted repair passed: 1→0 flags in 85.9 seconds. Independent actual decoded PCM verification of all 932 notes, exact hashes, native speakers and time grid passed; only the last flagged part changed, seven identical stems reused. The retained candidate is review-ready, not live-published. Actual reviewed score was explicitly approved only in an isolated local fixture, then packaged into eight 96 kbps MP3s (19,856,752 audio bytes), 1,616,211-byte manifest, exact 9,119,232 decoded samples per track. Private local Miniflare D1/R2 and loopback HTTP published and retrieved all 932 events, 12 score systems and identical eight audio SHA hashes in a 28,090,039-byte legacy-compatible response; no original PDF intake check was implied by the staged source-row fixture. Unauthorized read denied. Separate owner-private hosted synthetic staging (not production) exercised real service access, R2/D1 writes, protected member read, and idempotent final receipt with eight original full-length 96 kbps technical tone tracks. All eight hashes passed, 26,375,933-byte legacy response, unauthorized application reads/writes rejected. Descriptive publisher User-Agent and optional exact-origin Sites service-access token are supported; no credentials in code. Hosted production credentials, real Drive verified source ingestion and final live integration/approval are separate steps.

### Stable private Drive configuration and durable queue

`UEBEN_DRIVE_CONFIG` contains only the stable folder ID, exact owner IDs and explicit approval of the ownership proxy (versioned format). No individual file names, IDs, score hashes, history or mutable state are stored in this secret. `drive_intake.py` uses it for a live metadata-only preview; this preview intentionally has no history and cannot enqueue or transcribe. Import the existing reviewed history once via `--apply --data /private/data --seed-history /private/seed.json` using an authorized private transfer, not a GitHub secret or public Git history. The SQLite database retains the private seed and config fingerprint; normal refreshes use `--apply --data /private/data` and never accept another seed for the same database. Initial source records, duplicate/permission flags and separate mutable processing status belong in the durable database. New or removed scores require no change to the secret. Preserve verified source hashes and review state when refreshing metadata, hold missing/unowned items, and verify content/hash revisions before any transcription. Do not equate public ownership metadata with uploader identity; the owner explicitly selected this proxy. The staged Actions example tests the stable secret and read-only inventory only, without seed/state or score data in CI. Seven offline tests and two real local metadata refreshes (first private seed, second same stable config without seed) passed: 46 PDFs, 36 provisional, 5 owned held, 5 others excluded. No actual source downloads, transcription, or production queue change.


### Durable transcription checkpoints and budget protection

Persist private source-bound results immediately after each independent layout or notation pass and append a reservation event before each metered generation request. Record actual token usage when available; ambiguous requests retain the conservative reserved cost and do not retry automatically. Checkpoint files are atomically created with restricted permissions and fsync, and cannot be overwritten or silently replayed. Keep the whole authorized run directory on persistent private storage, not merely a short-lived CI artifact; preserve encrypted exports before expiry. This improves crash recovery but does not yet automatically replay a previous incomplete paid request. The earlier real-score benchmark covered 65 bars, obtained 55 bars of independent agreement, and had incomplete tie consensus; agreement is not accuracy. Its short-lived encrypted CI artifact is no longer available from the artifact listing. Reuse any authorized retained output if found; budget a new live validation only with explicit approval. The prior estimated/reserved $2 benchmark cap remains in force. New journal/pass code and 39 offline GPT tests pass, no additional paid calls.
