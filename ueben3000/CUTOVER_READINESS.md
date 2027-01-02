# Operational rollout — provisional plan, not an authorization

The new authorized source-to-private-player acceptance passed 2 January 2027:
12 verified tracks / 925 note checks, independent source/transcription and
performance-timing review, exact package hashes, private access rejection and
actual protected preview browser controls. The original source has **private
rendering permission only**, no distribution permission; it is not a live
publication candidate. No transfer or budget increase is authorized by this
successful technical test. Existing protected library and legacy schedule remain
unchanged until an explicit transition. A prior 932-note verified candidate and
actual read-only Drive identity/owner mapping have also passed private tests.

## Independently actionable work

- **Scheduled intake**: `scheduled_intake.py` is an explicit no-provider
  adapter, default read-only. Uses the existing proven Drive ownership mapping,
  metadata eligibility and exact source/version/authorized intake adapter.
  Oldest eligible candidates within capacity only; existing unadmitted jobs
  reserve capacity and the actual stage claim remains transactionally limited
  to two distinct sources per five hours. Exact committed intake is reconciled
  rather than downloaded again; uncertain acquisition stays held. Already
  published records remain held in metadata and use the separately verified
  refresh/history route; do not silently widen ownership or fetch a new edition.
  Seven original technical fixture tests pass. The separate `ingress_controller.py`
  composes the owner-filtered Drive and exact protected upload adapters under
  the stage controller's same exclusive lock. Registered refresh jobs reserve
  capacity; queued members' uploads precede eligible new Drive downloads.
  Acquisition attempts (even held failures) and durable jobs bound each pass.
  If upload priority is unknown, defer new Drive acquisition; already admitted
  work remains independently runnable. An interrupted or uncertain upload is
  held, not repeatedly downloaded. The worker-only receipt endpoint binds
  exact PDF bytes and acknowledgement to the admitted job, without granting
  private-render or distribution rights. Seven combined synthetic tests pass,
  including actual stage claims and separate rights holds. No automatic live
  entrypoint.
- **Private review reliability**: existing encrypted outbox/role separation
  and immutable offer/correction are verified. The transient cloud reviewer key
  is not assumed to survive. Isolated `review_recovery.py` and
  `review_recovery_client.py` plus separate D1/R2 recovery relay now implement
  owner-signed key-loss reissue. The distinct pinned Ed25519 owner public key
  and deployment hash authenticate an expiring exact source/review/evidence/
  original-envelope/previous-version/recipient challenge. The worker reissues
  only the already-retained verified plaintext, encrypting to the approved new
  RSA reviewer key; old ciphertext and all signed authorization history remain
  immutable. The new recipient proves exact packet and artifact hashes after
  decryption. New version requires confirmed prior receipt; lost ack and
  expired uncommitted authorization can be reconciled/renewed without new
  ciphertext. Corrected or withdrawn review cannot be reopened this way.
  Seven local tests and actual D1/R2 two-role HTTP reissue pass, including
  rejected unsigned/expired/wrong-role offers, exact renewal and retries,
  old ciphertext, latest version and original state. No private key, real
  owner fingerprint, actual review evidence, or route activation in Git.
  At cutover choose independently authorized durable owner key custody and
  pin its public fingerprint in worker and relay; never paste private keys
  in chat/Git, never use choir password as owner recovery authority. Key
  compromise (as distinct from loss) requires separate revocation and incident
  review. Until real custody and deployment are verified, unresolved reviews
  remain held; unrelated work continues.
- **Protected frontend**: desktop/mobile Pages generic subpath preview and
  separately built local-only protected library have passed actual Chromium.
  The latter reuses existing generic player/mixer/score/singing controls,
  real persistent D1/R2 API and original synthetic technical MP3, with
  password visibility, catalogue search, role-specific uploads and memory-only
  sessions. Mobile full-viewport player keeps fixed playback controls
  accessible; expiry while playing and explicit lock remove the frame and
  clear buffers/credentials, no offline export or actual score assets in the
  static build. No real backend origin, password, global unwrap key or public
  deployment. Actual microphone compatibility with the user's device/choir
  and real protected backend identity remain cutover checks.
- **Publication/operation**: provision exact stable production service roles
  only once where needed, do not put mutable source/queue/score lists in secrets.
  Validate no paid provider can start without a separate approved budget and
  independent exact-source permission, no live publication can start without
  distribution permission, complete package/protected player and destination.
  Prove rollback, interrupted receipt recovery, distinct queue/admission and
  old/new scheduler exclusivity before switching. Redesign / frontend cutover
  is separately reversible; keep existing library and route usable.

  Independent member-visible slot in `member-visibility.js` keeps the last
  approved exact immutable package accessible while a newer canonical revision
  awaits authorization or fails verification. Only the dedicated approval role
  may atomically switch it after exact distribution, staging, publication and
  live readback proof; D1 CAS and R2 rehash all assets. The Python
  `member_visibility.py` adapter checks the prior ledger receipts; the
  `member_visibility_client.py` local-only controller persists exact intent,
  reconciles a lost approval reply by lookup, performs independent readback,
  and restores the verified prior slot or suspends a failed first candidate.
  Revocation/withdrawal hides it; stale approvals cannot reactivate it.
  The legacy member API mismatch rule remains unchanged unless the explicit
  synthetic stable-slot mode is selected. Actual synthetic D1/R2 interruption,
  rollback, rights rejection, and HTTP/worker receipt/MP3 readback tests pass.
  Real member visibility source/rights approval deserves its own stable role,
  not mutable source IDs or files in secrets. No automatic live entrypoint or
  real production authorization was configured.

## Readiness evaluator (no deployment)

`cutover_guard.evaluate(plan, receipts, locked_receipt_shas)` returns a dependency
report; it performs zero external effects. Placeholder plan and verified-looking
fixture hashes in `simulation` can demonstrate the full gate sequence, but
`production_ready` is always false for simulation. A production-candidate plan
requires exact non-placeholder origins, immutable profile/Drive config digests,
explicit effect and budget scopes, externally persisted exact verified receipt
hashes bound to that plan, and a distinct owner cutover approval gate after all
prerequisites. This does not authenticate receipts by itself; the trusted
controller must obtain them from independent accepted stages and the owner.
There is no deployment function and no approved production evidence bundle
included. Five synthetic tests cover dependency ordering, placeholder rejection,
missing approval and inconsistent budget/publish scopes.

The actual owner decision is only needed after independent remaining gates are
ready: review the chosen real scope, destination, rights, operational budget,
and explicit scheduler/publication cutover. Provisional values can exercise
all safe paths now, never masquerade as real permissions or credentials.

## Inactive production-controller composition

`production_controller.run` now joins the exact scoped member clients, proven
Drive ownership refresh, upload/Drive ingress and stage executor under one
exclusive controller lock. A stale Drive listing defers new Drive downloads
without touching upload priority or already admitted work. Publisher processing
is restricted to exact prepared targets; known private-only jobs never transfer.
Ordinary authorized Drive/upload targets derive from the retained exact source
identity and protected member slot, not a mutable secret or display title; a
legacy Library source without an exact filename remains held. A prior incomplete
canonical revision must reconcile before another revision starts. Interrupted
publication/readback and member-slot approval use the original durable intents;
readback failure rolls back/suspends the candidate. Job selectors retain the
rolling two-source admission fence.

`budget_bridge` imports immutable opaque cost records from the known isolated
acceptance ledger before any new paid provider is constructed; unsettled calls
retain their maximum reserved cost and duplicate requests cannot be replayed.
An independently locked receipt is mandatory, including the actual previous
trial's debit. An authorized monthly budget cannot silently overwrite a different
existing policy. No real budget or scheduler is enabled by these code changes.

The controller now has a code-only `fly_production_boot.py` entry point, but
**no active schedule or deployed activation manifest**. It refuses to touch
the mount without independent exact owner-approved cutover locks and explicit
activation. `fly_budget_audit.py` can read only aggregate prior cost and
receipt digests under the controller lock. The reproducible code-only image
context includes both entry points; its default stays private staging. The protected hosted service credential preflight from the actual
Fly guest passed; it is not the final live route activation. Before enabling
actual routes and wiring the schedule, obtain owner approval of the concrete
operating policy, retain the previous member gate and rollback, verify deployed
active route behavior and exact scope locks, and prove only one scheduler can
acquire production work.
