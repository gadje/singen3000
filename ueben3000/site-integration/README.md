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
