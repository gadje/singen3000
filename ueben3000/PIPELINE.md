# Approved end-to-end migration design

The owner approved this flow on 31 December 2026. **No blanket human
sign-off**: ordinary cases move automatically once evidence and quality gates
pass. Unresolved passages go to the Dot first; ask the conductor only if the
Dot cannot resolve them reliably or a permission/interpretation decision
requires the owner. During validation, keep the current site and scheduled
production workflow unchanged; validate actual source-to-private-player
flow before deliberate cutover. No API spend without separately authorized
application-level caps.

## Pipeline contracts and order

The durable controller, on the private Fly volume, maintains immutable score
and render-profile revisions, the per-stage input digest and output receipt,
fenced leases, review outbox, an API cost ledger, and append-only events.

```
Drive ownership filter / protected uploads
   -> verify exact supplied source and content hash, deduplicate
   -> source receipt -> rights/private render permission
                    -> layout: source pages, systems, staves, bars and meter
   -> reuse exact verified transcription OR independent Sol readings
   -> compare every measure, pitch, duration, lyric and tie
   -> targeted Astra rereading of uncertain staff/bar crops
   -> Dot review if unresolved -> correction -> independent revalidation
   -> verified canonical musical result
      |-> compile performance timeline, model phonemes and profile
      |   -> native DiffSinger stems -> strict quality checks and bounded repair
      |-> source-bound score display and bar positions
   -> package both -> isolated private staging and playback/access tests
   -> separately verify distribution permission -> atomic revision publication
   -> read back live revision, gate and exact assets; retain previous revision
```

Source identity is a content hash, not a filename. Drive owner-match is a
provisional intake filter, not evidence that the file's musical distribution
rights are cleared. Authorized access to a score permits only the agreed
use. Changed source or profile produces a new revision, and previous
publication remains available if a replacement fails. New filenames, file
IDs and statuses belong in the durable ledger, never stable secrets. Keep
the existing published-first priority and at most two distinct scores per
five hours; the scheduler must enforce admission at integration, not count
individual voice or stage operations. Same-revision work may fan out where
dependencies permit. Never allow concurrent owners of a renderer/runtime.

### Transcription evidence

Use an existing verified exact-edition transcription when available, with
no paid API call. Otherwise use GPT-first with every page/system covered,
and independent readings of the original score, validated structurally
against the source map. Audiveris may corroborate; it is not the final
authority. Escalate only localized unclear/disagreeing passages to Astra;
retain earlier passes separately and merge only exact source-bound
evidence. Normalize and enforce clefs, transposition, key/accidental scope,
meter/pickups, divisi, complete timing/lyrics, repeats/endings, ties and
performance markings. No invention of missing music. A pair of model
readings agreeing does not prove correctness. Require deterministic
validation and sufficiently specific source evidence for resolved passages.
If confidence remains insufficient, create a review issue rather than
repeat the same costly prompt or present an unverified player.

The Dot receives a stable review ID and stage input hash, exact authorized
crop, independent conflicting readings, relevant checks, attempted targeted
repairs and permitted actions over an authenticated private review channel.
Its answer is an immutable correction artifact, not a bypass for verification.
The worker revalidates the changed passage in full musical context and
retains other stages/pass outputs. Never send raw score details, passwords
or tokens via public issues, commit metadata or notification messages. A
wake signal contains only opaque review identity; a durable outbox and
idempotent delivery acknowledgement prevent duplicate notifications. If the
Dot cannot decide, it asks George the smallest concrete question and
retains the rest; other scores continue.

### Audio and publication

Use approved model-specific native duration, pitch, variance and rest
cleanup settings for all five speaker configurations. Only parallelize
voices after measuring elapsed time, memory and QA on the same Fly hardware;
the exclusive score/runtime lock is retained. Use approved localized
repairs for failed energy/pitch/connection checks, do not waive flags or
substitute other voices. Check actual pronunciation, short notes and
unpitched techniques using appropriate evidence; no blanket pitch metric for
whispered/shouted passages. Unsupported notation or techniques stay held.
No edits to canonical score or audio solely to make a quality metric pass.

Package preserves aligned stems and images from the same timeline; require
hashes, exact sample counts, supported player schema, gate/navigation and
loop/mixer checks.
A source with private rehearsal permission but no distribution clearance can
produce an owner-private acceptance package only; this carries an explicit
private-preview-only receipt and false distribution flag. Preview transport
accepts that receipt only in its separate owner-private role, while all
publication clients and the controller continue to reject it. Upload immutable data and atomically change published
pointer only after all checks; read back and verify the actual published
revision. Keep the prior pointer/assets until verified; if the publication
receipt is uncertain, reconcile remote state before retrying. Do not expose
private assets on public GitHub Pages; static generic UI goes there later,
with a private authorized backend. Leave the live site unchanged until
staging acceptance and cutover.

### Spend, interruption and recovery

Set explicit per-score and calendar-month application caps; an external
account limit is not authorization. Reserve the worst-case token charge
before requesting paid generation, then settle verified actual usage.
Ambiguous calls remain reserved and cannot blindly replay. Paid outputs
and journals belong on the durable volume; no expiry-dependent artifact as
sole copy. All previous passes are reusable; no paid calls for deterministic
rendering, packaging or previously verified exact transcriptions.

Lease expiry proves neither that the worker stopped nor that an effect
failed. Move to reconciliation; verify actual process, durable artifact,
provider journal and/or remote publication receipt. Adopt the exact
completed result or authorize bounded retry only with evidence of a stopped
worker and no duplicate effect. A held stage never unblocks descendants.
Other independent stages and eligible jobs can progress.

## Controller interface and current implementation

`pipeline.py` implements the code-only SQLite controller in a separate
private root, not the existing renderer's queue or Drive metadata database.
`register` derives a source+profile revision identity, rejects concurrent
unfinished revisions of the same source, and preserves duplicate state.
`claim` uses transactional dependency gates, priority and a random lease
token. `heartbeat`, `expire`, `retry` and reconciled `complete` fence
stale owners. `put_artifact` atomically persists content-addressed evidence
with fsync and no replacement; each receipt binds exact upstream receipts,
source/profile and any correction. Check flags must come from the trusted
adapter's actual semantic validations, not a caller/public endpoint's
claims. The ledger validates receipt and artifact identity, not musical
truth. The publisher adapter additionally must validate independent
distribution permission and receipt against the real private backend.

`hold`, `pending_reviews`, `acknowledge_review`, and `resolve`
persist the Dot review outbox across restarts. A structured evidence manifest
binds job, stage, input digest and immutable crop/reading artifacts; the
correction envelope binds the exact review identity, input and evidence hashes.
A correction changes stage
input and requeues only the affected stage, which must pass real validation.
A durable transport still needs authenticated private read/write,
idempotent receiver acknowledgement (same review ID, retry-safe), and a
Dot wake/watch; do not send a public event containing score data. Until the
production adapter is wired, this is a local stub, not an actual notification.

`set_budget`, `reserve_api` and `settle_api` implement a private,
transactional monthly and per-source cumulative budget in integer USD
micros; duplicate request keys cannot be reserved again. The GPT provider's opt-in production binding requires a durable journal,
fenced stage claim and stable independent pass ID before even counting
tokens. Each request identity binds the exact scope, crop, prompt, schema,
model and pass; the ledger checks a source-bound rights receipt explicitly
authorizing remote transcription and reserves the worst-case amount before
generation. It stores and links the raw response before parsing and settles
verified usage. A prior reservation blocks replay after interruption, even
if the process restarts. Budget setting is a separately authorized admin
step and defaults to no paid requests. Existing isolated benchmark entry
points retain their bounded per-pass journal. Wiring the actual production
stage adapter to the opt-in binding remains required.

### Dependency-oriented implementation steps

1. **Controller/intake path:** secure one-time import of private source
   history, verify source rights/content, ingest immutable bytes, connect
   Drive/upload adapters and atomically map existing queues; enforce a
   two-distinct-score/five-hour scheduler admission. Controller tests are
   independent of actual Drive download/permissions.
2. **Recognition/review path:** canonical score and source-layout contract,
   localized staff/bar crop generation, per-source persistent independent
   readings, exact verification/repair/multi-pass merge; authenticated
   private outbox and Dot response submission. Use no new paid calls until
   needed and separately budgeted.
3. **Render/package path:** connect reviewed canonical event grid to native
   renderer, explicit strict QA and targeted repair before packaging; scope
   model/technique tests and two-voice benchmark independently. Keep current
   approved native settings.
4. **Publishing/dashboard path:** authenticated source registration and
   staging/atomic pointer/rollback, review and status view. Use new
   dedicated machine credentials once; do not load changing queue data into
   secrets. Exact source rights and verified player required before live
   publication.
5. Join paths for an authorized previously untranscribed actual score in
   private staging, with interruptions, duplicate delivery, budget
   denial, a review correction, full voice and playback QA, failed publish
   and receipt reconciliation. Repeat across diverse scores. Only enable
   production after all acceptance requirements succeed and deliberate
   cutover approved. Existing live library is the fallback.
6. Frontend Pages practice-room path can be built independently using a
   safe mock/private backend contract. Do not switch live routing until
   secure backend and deployment gates pass.

### Verified baseline, remaining risks

Actual Fly reviewed-score native repair passed 932/932 pitch events.
Private split publication passed real local payload and hosted synthetic
staging tests, not actual production cutover. Stable Drive configuration
read-only scan passed the ownership filter; persistent source history
transfer and actual intake remain unwired. Real-score GPT first reading
matched 799/806 exact pitch/onset/duration note heads against the existing
reference; two or more independent valid readings agreed on 55/65 bars,
all 660 accepted note heads matching that reference. Remaining ten bars
must be held for alternate localized reading/review. Total estimated
resumed trial cost $1.57, no assumption all scores have that cost/accuracy.
Existing proven scripts are retained; controller foundation is tested
offline, including passing 12 controller tests and 48 GPT tests (three
new provider-ledger tests). No external effects. Adapter integration and full private
end-to-end acceptance are the next gates.

### Intake, encrypted review relay and localized reading milestone

`pipeline_intake.py` is the trusted-side PDF intake adapter for already
authorized local, library, Drive or upload bytes. It verifies exact content
and origin access attestation, applies existing active owner filtering for
Drive, atomically binds immutable source and intake manifest to the same job,
and prevents duplicate bytes resetting stage history. Source stage checks
actual PDF parser readability, page count and encryption with stripped
subprocess environment; unreadable containers are held. Separate rights
records bind private rendering, remote transcription and distribution
permissions to the exact source, never to the ownership proxy. An unresolved
rights issue is a private review item (owner confirmation if genuinely
needed); a correction must submit a source-scoped independent attestation
and pass rights validation. Revocations/conflicting attestations require
explicit reconciliation. Actual Drive transfer/authenticated upload glue
and private history import are not yet deployed.

`review_exchange.py` encrypts the complete source-bound review evidence
and correction packets with per-direction, review-ID-bound AES-GCM keys
wrapped by RSA-OAEP. Each contained object's SHA is verified. Receiver
private keys remain separate; not in Git or public logs. Review relay
worker `site-integration/worker/review-relay.js` stores only opaque IDs,
hashes, ciphertext and state in D1/R2. Separate fixed worker and Dot service
secrets are required; neither role can perform the other's data operations.
The authenticated endpoint will be routed **only** at
`/review-relay`. Its D1 migration uses `REVIEW_DDL`. The HTTPS client
`review_client.py` refuses redirects, checks byte hashes and persists exact
randomized envelopes before offer. Lost acknowledgements, duplicate
delivery, worker restart after correction commit, conflicting correction,
and exact receipt consumption are tested on actual local Worker/D1/R2
through Python over loopback. Resolved local pending reviews can be
withdrawn rather than generate repeated messages. No actual hosted
review channel or Dot wake schedule has been enabled yet. Next use isolated
owner-private staging, configure dedicated stable role credentials and
recipient public keys once, verify access and real service wake/poll with
synthetic evidence before provisioning on production. Never put mutable
review/queue contents into GitHub secrets.

`localized_review.py` uses reviewed or two matching staff-band layout
readings; preserves full system width (clef/key and accidental context) and
asks for only the targeted contiguous bars on that single lane. It
regenerates exact original-source crop hashes during merge, requires
distinct independent readings, rejects disagreement, missing lanes/bars
and tie inconsistency. It never substitutes uncertain raw notes. This is
a validated offline stage building block; actual visual band proposals and
production GPT routing must still be integrated and tested against approved
source evidence using the explicit budget ledger.

### Native compilation, worker and packaging adapters (1 January)

`pipeline_compile.do_compile` binds source-approved canonical notation,
explicit pronunciation evidence for every note (dictionary entries are only
suggestions), the exact approved native profile/code hashes and frame-level
performance metadata. Missing pronunciation evidence becomes a private review
item. `pipeline_display` checks original source crop bytes, independently
reviewed ordered bar coordinates and full coverage. The combination is tested
on original technical fixtures, not a new paid score transcription.

`pipeline_native` uses the existing persistent native worker and its exclusive
locks. It claims only the exact compiled job; it does not run other legacy
queued jobs. An already-completed matching candidate may be adopted only after
actual archive/graph fingerprint verification and exact output verification.
A failed or ambiguous native effect stays in reconciliation. PCM checks
independently rescan the actual sample data, including short notes rather than
accepting the prior skipped-note count, rest-envelope interiors and gross
boundary discontinuities. Two repair attempts maximum per exact input, recorded
before inference; no repetition after an ambiguous interruption. Unresolved
flags produce a bounded private excerpt review, never automatic approval.
Packaging invokes the existing split packager with source-bound images,
exact checked PCM, independent distribution permission and actual MP3 decode
validation. Test fixture model reports and inventory are explicitly mocked;
they cannot count as actual Fly synthesis.

`pipeline_runner` provides one bounded scheduled stage dispatch, immutable
adapter source inputs, a separate-connection stage lease heartbeat, exact
render adoption after lease expiry, and failure-to-reconcile rather than a
blind repeat. Verified existing exact-edition notation can bypass paid
transcription only when the importer supplies both exact prior candidate and
independent reference plus prior acceptance receipt: the independent verify
stage still executes. A missing reference asks for exact evidence. The
staging/player/live publication adapters are intentionally not enabled by this
runner yet. The actual prior repaired Fly candidate gets an independent
read-only PCM quality check, with no rendering or deployment; results will
determine whether thresholds need validation or a localized quality review.

### Private preview and publication integration

The transport-only private staging Site supports a separate immutable
`private-preview/<source>/<package>` namespace. The preview write role cannot
read candidates; short-lived HMAC read tickets bind the exact source and
package and cannot be used on another package or on the member library.
Preview finalization checks actual manifest and every stem hash, never
changes a published player pointer, and exact retries reuse existing bytes.
The generic preview requests verified audio only after an authorized ticket,
decodes and validates the exact package, and exercises shared-clock play/pause,
seek, loops, tempo, per-voice mixer, metronome and locking. It is an acceptance
interface, not a replacement for the existing member rehearsal UI.

`preview_client.stage_player` completes only after actual authenticated
readback, role isolation and an independent executed browser control test.
`pipeline_publish.Publisher` requires an explicitly enabled destination
separate from the private preview origin, source-bound distribution
permission, an exact previously verified package, and a durable publication
intent. First publication retains the existing source registration and split
protocol; refresh uses the existing atomic revision compare-and-swap.
`live_verify` independently reads the actual member player, rejects
unauthenticated access, and compares all metadata and decoded MP3 bytes. Lost
receipts reconcile the same intent and immutable candidate; no automatic
rollback based on a network failure. The runner enables these adapters only
when explicitly configured. The real member-facing cutover still requires
actual protected player and authorized Drive/Fly acceptance. No protected
music or operational secrets are included in Git.

### Independently timed solo or divisi on a single printed staff

Do not force two independent rhythms into a chord-head sequence. If both
independent readings explicitly report overlapping rhythms, hold before
making additional monophonic Astra requests. A source-bound independent
scope review declares the printed parent, supplemental voice identity,
explicit upper/lower role, and exact active bar labels. The original
layout receipt, crop bytes, paid responses, and source hash stay immutable.
An expanded layout is derived from that durable reviewed scope. Outside the
reviewed active range a supplemental voice is silent; within it, independent
per-voice durations, lyrics and ties must be validated, never inferred.
Retain existing unaffected parent readings; reread only affected staves
with the two-line schema. Subsequent new split systems use paired expanded
Sol readings from the outset; only unresolved regions escalate. Full
cross-system tie continuity, independent source review, compile, and audio
gates remain mandatory. Unsupported additional voices or uncertain scope
are held rather than flattened.

A refusal by the application's worst-case reservation gate is a distinct
pre-generation budget stop, not an ambiguous remote failure. Hold the
exact current source crop and any already-paid passes for independent
review without increasing spend. Uncertain API transport/response status
still requires reconciliation and is never automatically replayed.

### Performance timing review

For a fresh controller compilation, obtain a source-bound performance
review after exact written notation and divisi are verified. Explicit fixed
timing remains supported for genuinely straight, constant-tempo material.
Swing, rubato, fermatas, tempo changes and nonuniform meter instead use an
exact rational written-quarter-to-performed-seconds map which includes every
note boundary (including merged ties), bar boundary and chosen beat. No
pitch, phoneme, note order or model settings are modified. The same timing
map determines native sample frames, displayed bar times, player note
events and explicit metronome beat times. The approved timing proof binds
the resulting native job; a missing or nonmonotone mapping is refused.
The staged and member UIs use the supplied beat times, including seeking,
tempo scaling, loop boundaries and count-in, with a legacy uniform fallback
only when no explicit grid exists. A changed timing plan is a new reviewed
performance candidate; existing approved render identities remain immutable.

When a paid transcription reaches its explicit cap, the held review includes
the exact effective layout, available original source and unresolved suffix
scope, and the already-completed prefix. A bounded source reviewer may submit
multiple normalized uncompleted crop readings in one authenticated correction;
no new API calls or boot-per-crop is required. Previously reviewed corrections
remain immutable unless an exact adjacent-system tie review explicitly
supersedes the prior correction, preserving its original hash in history.
Cross-system boundary discrepancies are reported with both exact adjacent
source crops, lane, outgoing/incoming pitch sets and retained readings. The
full tie gate is still mandatory after correction.

### Isolated no-paid continuation on Fly

After a capped private score trial stops, subsequent source-review,
verification, compile, display, native render, audio QA and package work can
boot the same existing encrypted volume without ever attaching an API key.
The isolated ledger may use only settled exact retained responses or
source-bound manual corrections. The entire paid-reservation and budget
journal must remain unchanged, and the original unrelated native queue rows
are checked before and after the invocation. No other source or production
publication is enabled. Rendering starts only after verified compile and
display and a free-space check against the actual expected PCM size.
Owner-private preview remains explicitly disabled until its hosted interface
is verified. The orchestrator restores the exact original stopped image and
configuration and checks stable secret metadata unchanged. The example
workflow stays inactive until an actual trial is restored and ready.

Later discovery of a genuinely independent voice can monotonically extend an
existing reviewed polyphony plan. Earlier assignments and paid pass scopes
remain unchanged, and the added lane must be silent before the new reviewed
anchor. The exact current source crop is independently corrected in the new
expanded scope; previous corrected drafts are extended only by source-reviewed
silence. Both original and extended scope identities remain content-addressed.

Explicit divided-voice review may merge independently notated source lanes
into the same approved numbered rendering voice only with a source-bound
merge declaration listing all contributors, identical destination label,
part and octave, and nonoverlapping exact note times. Silence from either
source does not suppress the other; no simultaneous notes are deduplicated.
Canonical parsing still verifies ties, durations and the final exact voice
grid. This permits an independently timed lower voice on a brief passage
to use the same numbered voice as chordal divisi elsewhere.

Pronunciation review evidence includes the exact locked phone-token inventory
for each selected voice model. Explicitly approved syllables and continuations
are checked against that inventory and canonical note IDs before the native
job is built. Invalid phone selections become a new source-bound held review
with the prior rejected artifact and reason; repair does not reset or discard
the earlier score, timing or divisi corrections. The private preview adapter
must explicitly set and match the pinned owner-private origin before use.

### Adaptive notation gap detection

For a new score with no prior corrections or expanded scope, acquire the
independent base readings across systems before costly localized rereads.
Keep the same semantic pass IDs and immutable source crops: completed
responses are never bought twice. Stop the initial scan at a budget limit
or a suspected independent voice, since later staff scopes could change.
A source-bound per-system report names each disputed/missing bar and lane,
classifies diagnostic issues (duration/rhythm, tie/arc, shared notehead,
independent voice, pitch/clef, lyric, layout/coverage or unknown), and links
the exact independent readings. It is an aid to routing and review, not a
verification receipt. Valid agreeing cells are retained, and targeted
rereading is confined to disputed passages. Newly discovered independent
voices still require source-bound scope evidence before extending the
voice map; never assume missing music is silence or flatten a second line.
No-paid continuations do not initiate scans; the budget gate, tie continuity,
independent exact source review and publication gates remain mandatory.

#### Whole-source independent-voice metadata review contract

`independent_scope.py` is a no-provider source-review helper. Starting from the
exact existing `ueben-independent-voice-scope-request-1` artifact, the review
adapter can supply two distinct, externally locked independent source readings
of every affected staff/bar on **all original systems**, including explicit
single-line or shared-rhythm observations where no independently timed lane
exists. The helper validates layout, source, original crop and cell identities,
complete coverage, two independent reading IDs and exact retained SHA values.
It proposes all active bars at once, or returns exact disputed cells/roles for
localized reread. If a pair cannot confirm the original independent-voice trigger
it stays held rather than treating the staff as monophonic. No note data is
inferred or modified. A proposal is not an approval: only the separate exact
reviewed part mapping and source-scope review may produce the existing initial
polyphony plan; existing scopes still require the monotonic extension gate and
exact affected-system correction. This is a no-provider contract for the
review worker, not new paid metadata calls or code that grants publication.
