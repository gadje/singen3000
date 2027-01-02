# Proposed protected Site patch (not deployed)

The files in `worker/` are a proposed patch against the code-only snapshot from Site commit `b0809e0d95cfcb40ae91101b172d622868f3a551`. Original reference remains in `../site-source/`. Compare against **fresh live source** before applying: `access.js` dispatches the new `/queue-publish`, `queue.js` guards the legacy completion update with `status='Queued'`, `pieces.js` adds Publishing/Needs review to the existing duplicate/review block, and `queue-publish.js` is new. No access, deployment or D1/R2 changes have been performed. Existing schema uses unconstrained text status, but verify live schema and UI display before deploying. Leave `index.ts` and all existing score/player assets and gate settings alone. The shared validator is unchanged.

Run `node --test site-integration/tests/*.mjs` from `ueben3000/`. Optionally set `UEBEN_SYNTHETIC_PLAYER` to a private, original, approved technical test package to exercise its actual format. The tests use fake D1/R2 and fake-only test credentials; no network routes are called. Do not copy production credentials or musical fixtures into this directory. The proposed patch is **not production-ready until live-equivalent staging and original Site tests pass**; see `../SCORE_WORKFLOW.md` for the cross-store recovery caveat and review gates.

## Split publishing test (isolated; no live changes)

The new `/render-publish` endpoint and split-storage reader preserve older `/pieces` players. Dedicated 64-hex machine secret plus exact queue job key; no upload password, no new public route in production. Configure those credentials only in separate private staging before a deployed test, and keep source score and R2 inaccessible. Run from `ueben3000/`:

```sh
npm ci --prefix site-integration
UEBEN_RUN_MINIFLARE=1 node --test site-integration/tests/*.mjs
python -m unittest discover -s tests -p test_package_split.py -v
```

The test uses the real local Miniflare D1/R2 implementation and actual loopback HTTP calls from the Python client, synthetic generated tones only. It simulates D1 finalize failure after R2 writes, confirms the player stays hidden until Published, and verifies all eight 96 kbps MP3 SHA hashes through the original member reader. A payload larger than 22 MiB succeeds without lowering bitrate. This is not a hosted Site test or production deployment.

## Inactive persistent member API prototype

`worker/member-api.js` is an isolated production-shaped token-only bridge for
future Pages integration. It is not wired into the live route. It rejects hosted activation unless invoked through the separately guarded
hosted dispatcher with exact operator config and deployment/approval pins;
no credentials or actual activation configuration are included here.
Private D1 stores SHA256 of opaque short-lived random role capabilities, group
revocation and expiry, hashed trusted-ingress rate-limit windows (atomic SQL),
and an explicit current source/package/rights allowlist. No globally reusable
legacy decrypt key or internal legacy ticket is sent to the frontend. The
separate member and upload roles are verified on every request. Revocation
survives worker restarts; expiry is enforced even before synthetic maintenance
prunes old session/rate rows. Exact HTTPS frontend/backend origins, CORS allowlist,
no-store and strict content/size checks; the authorized ingress identity must
be supplied by a trusted platform adapter, not an arbitrary HTTP header.

The approved-source table is provisioned only by an authorized publication
adapter after exact distribution permission and verified immutable package,
never inferred from file ownership or created by member authentication. The
prototype serves only an approved exact `split-v1` currently Published package;
it checks active revision pointers (rejects a changed revision until separately
approved), immutable manifest and existing split-storage stem hashes. Existing
legacy entries remain on the existing protected backend. Authorized uploader
uses the existing internal queue handler (server-side legacy scoped ticket,
never exposed), valid PDF content/filename rules; queue admission is not score
rights, transcription authorization, or publication. Actual CRUD roster,
production ingress/rate configuration, stable role keys, rights-to-approval
provisioning and migration of legacy members/players remain later decisions.

Five isolated Miniflare D1/R2 tests pass: role and exact package read, no unauthorized
source metadata, raw token hashes only, atomic rate bound, upload admission,
revocation/expiry restart retention, source revision approval and pruning. A
local HTTP browser fixture generates an original one-second technical sine MP3,
serves it through the real private member API from the exact published synthetic
package, and checks browser login/decoded stem hash/upload/missing permission/
logout. It is not a real choir rehearsal piece and never writes to the live Site.

### Exact member upload → private scheduler intake bridge

`member-upload.js` handles the new authenticated upload route (synthetic mode or inactive
hosted dispatcher with explicit operator activation). It stores a content-bound immutable upload receipt first, validates the
supplied PDF container and exact R2 bytes, then atomically commits the queue
row and provenance receipt. Retries of the identical staged source reconcile
without creating another job. Unknown legacy queue rows remain untouched: a
file name or existing row never proves member upload provenance. A dedicated
machine-only role (`UEBEN_UPLOAD_INTAKE_SECRET`, future stable provisioned
secret, never a browser password) can list bounded exact queued receipts, read
and verify the exact PDF by source/receipt SHA, and acknowledge only an explicit
durable job ID. No CORS/browser access, no private capability in user responses,
no arbitrary source read, no automatic rights, transcription, or publication.

`upload_intake_client.py` consumes this exact private transport in explicit
acquisition mode; default only plans, and the two-distinct-source intake capacity
is shared with other pending jobs. Exact root/source receipt is bound to the
private intake ledger and the already minted queue key is stored privately
(destination-bound), not in changing GitHub secrets. If an acknowledgement is
lost, re-offer the same durable source/job receipt without redownloading or
rerendering. Separate independent rights and distribution permission still gate
any provider/publication; same-backend publication may reuse the existing exact
admitted upload capability only after that gate, never a different destination.
Old upload rows require their own provenance migration/review. No live route or
queue is changed. Local actual D1/R2 and HTTP/Python tests use one original
technical PDF and test-only roles (no real score or token).

### Independent member-visible revision slot (local-only)

The synthetic stable-slot mode uses an independent D1 member-visible pointer
backed by immutable, exact source/package/rights/stage/publication/readback
proof. A canonical publication pointer change does not expose an unapproved
replacement or hide the last approved revision. The dedicated member-approval
machine role verifies exact published candidate, manifest and every stem
before atomic proof/slot CAS; separate rights evidence and complete prior
pipeline receipts are checked by the Python proof builder. Exact prior slot
rollback or safety suspension preserves approved/withdrawn state on a failed
member readback. The durable worker adopts a lost approval response by exact
proof lookup without repeating/transcribing/rendering the source. Tests
exercise a D1 transaction interruption, prior package readback, rollback,
withdrawal, and real loopback HTTP original technical sine MP3 readback from
the isolated worker. This is a separate inactive mode, not a production route
or rights grant. Legacy publication and member API remain unchanged by default.


## Inactive hosted-route dispatch and configuration

The proposed patch has a separate hosted adapter in `worker/hosted-routes.js`
and `hosted-policy.js`; the original gate delegates only the exact new API
route set, leaving legacy protected routes alone. No deployment command is
provided. Default, malformed or partially configured mode denies new routes.
Hosted mode requires exact HTTPS page/API origins, dedicated separate secrets,
stable member slot mode, exact deployment scope, and an independently locked
real cutover receipt configured only by
the authorized operator. A placeholder receipt is not production permission.
The Cloudflare adapter prefers runtime-provided `request.cf.colo` and sanitized
`CF-Connecting-IP` for the rate-limit identity. The actual Sites dispatch
fixture omitted runtime colo but rejected direct `CF-Connecting-IP` spoofing;
forwarded/user-id spoof attempts did not alter the edge identity. A separate
`sites-edge-verified` mode requires an independently locked ingress-probe SHA
bound to the exact deployment; it cannot be enabled by an incoming header. A
browser-supplied forwarding or identity header is never a substitute. Without
trusted runtime metadata or that verified deployment-scoped pin, login fails
closed. The revised adapter passed actual external HTTPS login, CORS, role
and revocation checks in the separate synthetic fixture; the real deployment
must independently recheck the platform property and spoof rejection. Hosted review recovery is a distinct owner-private Site route and deployment
scope, not part of the public member backend or its secret bundle. Ordinary
rendering does not require the owner signing key. Existing stage roles and legacy routes remain unchanged.

`tests/hosted-routes.integration.mjs` uses Miniflare D1/R2 and technical
placeholders (no real network or activation) to prove exact-origin denial,
missing/mismatched configuration, Cloudflare ingress validation, per-client
rate bounds, separate roles, revoked sessions and machine path isolation.
Existing local member/review/visibility regression tests still pass. The
previous independent temporary HTTPS fixture used the exact local synthetic
routes and verified real external transport; this code-only hosted adapter
must still be checked in the actual deployment environment.


## Real configuration preflight (inactive) and scoped readback

The proposed real member backend has a dedicated readback machine role. It
can mint a two-minute listen capability only after an exact source/package/
member-proof has become the approved stable slot. The scope is bound
atomically to the hashed session, and catalogue, upload, any other source,
changed proof or changed package are denied. A worker never receives a choir
password or general member token. Separate member approval and readback
roles are required. The Python client uses independently locked real cutover
receipts and an exact stable per-backend credential bundle (no mutable source
IDs, no key values in Git); test fixtures cannot authorize real use.

`worker-hosted-preflight` and `worker-recovery-preflight` are dedicated,
read-only, machine-authenticated routes enabled independently of activation.
They report only aggregate role/schema/deployment/ingress readiness and verify
the actual owner public key fingerprint in the private recovery environment.
They never read score payloads, mutate schema or open member access. A
deployment-specific ingress test must verify exact HTTPS transport and
spoof rejection before activating the hosted mode. Use
`node build_hosted_schema.mjs NEW_DIRECTORY member|private-review` for
a code-only additive schema candidate, compare against the real Site's
migration history, and apply only through approved deployment. The old
library remains unchanged until new package readback and owner cutover.

The hosted legacy reader also follows the approved stable member slot once
activated: the old approved version remains available while a new canonical
publication is verified using the dedicated machine-only publication readback.
No first unapproved split item can appear through the legacy reader; the
preflight inventory returns only split/approved/legacy counts and must be
reconciled before enabling it, so existing recordings are not accidentally
hidden. Old legacy non-split content remains in its existing authorized route
until exact-edition conversion and rights evidence are verified. The hosted
legacy upload route produces the same durable upload receipt, and direct old
player write is disabled once hosted mode is active. Canonical and member
readback are distinct; neither uses choir passwords in the worker.
