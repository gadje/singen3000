# Full authorised Drive score benchmark — isolated, draft only

The prior small original-fixture benchmark did not establish accuracy on real
choir notation. The next test uses a complete user-authorised four-page score
with 65 measures and 12 reviewed systems. Its source, share link, prior player
reference, raw transcriptions and review notes must remain outside Git. The
existing public rehearsal site, production queue and scheduler must not change.

The score includes chordal divisi, tempo/expression changes, accidentals and
triplets. A compact, per-stave chord-aware benchmark schema records simultaneous
pitch heads and pitch-specific ties without silently splitting vocal parts.
It uses the same budgeted GPT provider and exact source/crop SHA binding as the
existing notation pipeline. Independent Sol readings are staged: first exhaust
full-score coverage, then make an independent second pass, then try Astra on
disagreements only to the extent remaining budget permits. No automatic retry
on provider error. The benchmark cannot approve, queue, render or publish a
piece; source-specific voice division and tempo normalization are separate
review gates. Agreement is not independent proof of accuracy.

For an isolated CI trial, read the exact authorised source from the
`UEBEN_BENCHMARK_SOURCE_URL` repository secret (Drive file share link, not a
folder). Validate the bytes against the reviewed source SHA before any model
call; download with no OpenAI credential. Keep the existing API key in the
one isolated transcription step, with application reservation capped at $1.65
and the existing $2 API project budget unchanged. Previous completed trial
estimates total $0.238174; even reserving the earlier failed $0.088776 trial,
the cumulative maximum estimate is below $2. Actual billed amounts still
depend on the account and API rate schedule.

Only aggregate usage, validation and coverage counts may be printed. Encrypt
the private result using the reviewer's RSA public key and fresh AES-256-GCM
key (`benchmark_envelope.py`), then retain only the encrypted artifact. The
matching private key stays outside the runner and Git. Compare decrypted
candidate events against the private prior rehearsal player reference with
`gpt_real_benchmark.py compare`; it measures exact note pitch, onset and
duration precision/recall, merging explicit adjacent pitch-specific ties.
Prior player data is a comparator, not an independently proven gold standard.
Lyrics, phrase marks, tempo interpretation, divisi assignment and audio still
require an independent source review. No score or musical data is printed in
the public artifact logs.

Offline verification: 28 existing GPT tests passed, with six new tests for
chord-aware parsing, invalid/uncertain/broken notation rejection, independent
agreement, cross-system tie consensus, full first-pass ordering and partial-tie comparison. Two encryption tests check roundtrip and
tamper detection. Actual local preparation of the authorised PDF confirmed all
12 crops cover all 65 numbered measures. No paid real-score trial or production
changes are made by this documentation checkpoint.

## Guarded draft handoff (offline)

`gpt_chord_handoff.py SOURCE RESULT PLAN OUT` supports simple synchronous
one- or two-voice divisi per printed stave. `PLAN` is a private JSON object
with format `ueben-chord-playback-plan-1`, source and scope SHA-256, title,
composer, explicitly reviewed fixed BPM and meter (`[beats, beat_type]`),
reviewed bar dynamics marks, and `staves` keyed by printed stave name. Each
stave has `parts` in descending pitch-rank order (each with `part` and `label`)
and an explicit `unison` policy (`single` for one voice, `both` for two).
`linear_playback_reviewed` and `divisi_assignment_reviewed` must both be true.
The plan is bound to the exact source SHA and scope content hash. It cannot
establish that a chosen tempo, divisi or dynamics interpretation is correct.
The handoff rerasterizes the source, checks every crop/spec, recomputes paired
valid readings, rejects incomplete consensus and cross-system or cross-voice
tie conflicts, and validates the resulting linear MusicXML. The output receipt
expressly denies score verification and render permission. It does not
synthesize, enqueue, or publish. Source markings that cannot be represented by
this fixed-tempo, synchronous model must be resolved separately before the
plan is reviewed; no silent approximation is permitted.

The comparison now includes per-voice and per-system exact event metrics,
F1, observed bar numbers, and coverage-only exact metrics alongside the
full-score metrics. Successful coverage alone is never accuracy or approval.
