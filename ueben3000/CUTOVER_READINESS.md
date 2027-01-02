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
- **Private review reliability**: existing encrypted outbox/role separation,
  exact recipient public key and immutable offer/correction are verified.
  A transient assistant computer can disappear; do not depend on its local
  private receiver key being durable. Before general cutover choose secure
  persistent reviewer key custody and recovery, or implement an owner-approved
  exact reissue protocol: old encrypted envelope remains immutable; a new
  authorized recipient public key, source/review/old-envelope digest and new
  version must be bound by authenticated owner-role approval; the worker on its
  encrypted volume re-encrypts only the already-retained exact evidence. Never
  publish plaintext or private keys, reissue absent ownership proof, or infer
  existing key custody. If no verified recovery/rotation route is available,
  hold unresolved reviews and keep the remaining independent work running.
- **Protected frontend**: desktop/mobile Pages generic subpath preview can be
  tested independently, with private library/real login disabled. Cross-origin
  short-lived listen/upload role contract and local synthetic backend are not
  actual production auth. Do not copy legacy global decryption key to Pages.
  Verify the real protected backend and token rights at exact configured origins
  before allowing any private library in the static UI; public redesign,
  association details and legal text require current verified user approval.
- **Publication/operation**: provision exact stable production service roles
  only once where needed, do not put mutable source/queue/score lists in secrets.
  Validate no paid provider can start without a separate approved budget and
  independent exact-source permission, no live publication can start without
  distribution permission, complete package/protected player and destination.
  Prove rollback, interrupted receipt recovery, distinct queue/admission and
  old/new scheduler exclusivity before switching. Redesign / frontend cutover
  is separately reversible; keep existing library and route usable.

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
