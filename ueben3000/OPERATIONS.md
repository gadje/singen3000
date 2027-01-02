# Üben3000 operations and CI

## Running production (2 January 2027)

- The approved Fly worker is active on its single existing encrypted
  persistent volume, with hourly scheduled wake-ups and a durable limit of
  two distinct source admissions in any five-hour window. The previous
  ChatGPT job schedule is paused. Do not start a duplicate worker.
- The worker enforces the active, independently versioned private budget
  policy with monthly and per-score ceilings. The OpenAI account/project
  limit is independent. Exact verified transcription reuse
  does not invoke OpenAI. Changes to budgets must preserve reservations,
  scope, receipts and the owner-approved policy revision chain.
- The existing protected member library is live. It is not replaced by a
  GitHub merge. A public practice-room deployment and DNS changes are separate
  owner-approved operations. Preserve previous verified releases until
  verified replacements become visible atomically.
- Uncertain sources, rights, notation or acoustic quality are held for
  source-specific review rather than silently guessed, published or lost.
  The private review path is independent of CI.
- Source PDFs, transcriptions, stems, model weights, database files, service
  credentials and review decryption material remain in authorized private
  storage, never in the code repository or Pages build. The model manifests
  and explicitly original synthetic technical test fixtures are code inputs.

## Test only, no deployment

The single `.github/workflows/ueben3000-ci.yml` workflow replaces 45
branch-specific migration/acceptance workflows. It runs on PRs and relevant
main changes; it uses only read-only checkout access, pinned dependency
versions and disposable synthetic local fixtures. It does not read repository
secrets, contact OpenAI, Drive, Fly or the live member library, deploy, publish,
change DNS, modify budgets or start a worker.

Its tests cover the Python durable controller and ingestion, rights, review,
notation, native renderer contracts, budget, publication and repair; isolated
D1/R2 and HTTP backend and protected frontend; actual Chromium playback and
access controls against original synthetic fixtures; large split transport;
plus the dependency-free experimental direct-phone and technique contracts.
Private-model audition tests requiring separately retained model weights and
WAV evidence are not CI fixtures and are not represented as a fresh model
quality audit. Real source/acoustic acceptance is subject to the existing
production approvals and remains independent of routine software tests.

## Historical tools

All one-time rollout, staging, paid-trial, budget-update, and production probe
workflow definitions remain recoverable in the pre-cleanup Git commit
`682fbb0678fc8a13855ca293c9140058fdad756b`. They are intentionally no longer
registered as active GitHub Actions workflows; their historical machine,
image, scope, cost, and authorization locks are not reusable permission.
Operational Python code and regression tests remain available. A future
production operation needs a newly verified explicit scope and suitable
operator workflow; do not resurrect a historical push trigger. The already
running Fly schedule and private budget endpoint are independent of GitHub.
