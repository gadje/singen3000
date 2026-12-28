# Phase 2 — reviewed score to protected player

No paid API is required for the deterministic parts. The OMR tool, MusicXML parser, model dictionaries, local ONNX renderer and FFmpeg encoder run locally. A human or an optional AI-assisted review is still needed for uncertain score readings, missing lyrics, syllables, pronunciation, divisi, timing and musical quality. An opt-in GPT transcription provider is implemented separately from the network-denied synthesis worker; it is not deployed or live-tested. All source and generated musical files, review documents, audio and layout crops belong in private storage outside Git.

## 1. Optional PDF recognition (draft only)

Install a trusted Audiveris executable locally. For production, run Audiveris within a low-privilege, network-isolated environment; the provided wrapper strips inherited account credentials and proxy variables but does not itself enforce the same process-level network confinement as the DiffSinger renderer. Its private output directory must be fresh. It keeps logs, source and raw OMR output, with a SHA-256 receipt and a mandatory review flag.

```sh
python omr_draft.py /private/score.pdf --audiveris /path/to/Audiveris --out /private/omr-draft
```

Compare every staff, repeat, bar, rhythm, pitch, lyric and divisi to the original. Correct the MusicXML in a notation editor. You can also start from a user-provided verified MusicXML/MXL directly. Audiveris is not a trusted source of final musical truth and this adapter will not invent missing notation. Never consume a source unless its rendering is authorised.

## 2. Inspect and map the reviewed MusicXML

```sh
python score_prepare.py inspect /private/reviewed.musicxml
```

Write a private `mapping.json` with an explicit `bpm` (integer quarter-note tempo), `title` and `composer` if not available in the score, `parts` array with `{ "part_id": "P1", "staff": "1", "voice": "1", "part": "S", "label": "Soprano", "verse": "1" }` for every required line, and `ignore_lanes` mapping any other *pitched* lane ID (`part/staff/voice`) to an explicit reason (e.g. piano accompaniment). Add reviewed `marks`, the existing player’s dynamic markers `[bar_index, level]`, strictly increasing from `1` through the final bar boundary (number of bars + 1). The level is between `.05` and `1.3` and must reflect the reviewed score; use a flat pair only if appropriate. Explicitly set `allow_pickup` and/or `allow_short_final` for incomplete first and final measures if not marked implicit.

This conservative adapter handles common score-partwise MusicXML and MXL, divisions, time signatures, rests, backup/forward, explicit monophonic voices on the same stave, tied notes, pickups and fixed tempo. It refuses overlaps in one voice, mismatched bar grids, unsupported microtones, repeats/jumps/endings, transposition, cue/grace notes, ornaments/fermatas and variable tempo. For such notation, unfold or explicitly resolve the timings in a verified working transcription before import, with the original score kept intact. Chords in one vocal lane must be split explicitly. The existing player uses an integer quarter-note BPM, so compound tempo indications are converted/checkable only if equivalent to the chosen constant quarter BPM. Score recognition is not universally automatic.

## 3. Prepare phonemes and inspect the draft

```sh
python score_prepare.py draft --source /private/score.pdf \
  --musicxml /private/reviewed.musicxml --mapping /private/mapping.json \
  --models "$UEBEN_DATA/runtime/models" --out /private/review-draft.json
```

Use the exact original source PDF for the source hash (or the actual user-provided MusicXML if there is no PDF). The draft binds both files independently and includes extracted note IDs, pitches, timing and lyrics. Suggestions use exact local voicebank English dictionary lookups, with a cross-voice lookup as a suggestion only when all resulting tokens exist in that model. Multisyllable words, absent lyrics, melismas, split syllables and OOV text must be resolved manually. No guesses are accepted. For other languages provide verified model-specific tokens and language IDs via the named `language` or `token_languages` fields; not every bank supports all languages.

For each note set `pronunciations[NOTE_ID]` to exact model `phonemes`, zero-based `nucleus` index of the first vowel, explicit `language: "en"` and `confirmed: true` only after review. For a genuine reviewed melisma continuation, instead supply `confirmed: true` and `continuation_of: "<first syllable note ID>"`, with no new phonemes. The compiler preserves the reviewed contiguous note grid in the same syllable. No fixed `durations_frames` or flat f0 fallback is allowed. The approved English-model native duration/pitch/variance predictors supply actual phoneme timing and pitch expression, with score-aware bounded phrase context and smooth rest cleanup. Other-language use is blocked until explicitly validated; do not silently substitute English tokens. Shorter than 24-frame voiced notes require listening review. Check actual pronunciation, melismas, joins and note timing by listening. Set `score_verified`, `render_permission_confirmed`, and `reviewed_by` only after resolving original/source correspondence and permission for private rendering.

```sh
python score_prepare.py build --source /private/score.pdf \
  --musicxml /private/reviewed.musicxml --review /private/reviewed-draft.json \
  --models "$UEBEN_DATA/runtime/models" --job-out /private/render-job.json \
  --metadata-out /private/player-metadata.json
python worker.py enqueue /private/render-job.json
python worker.py run --limit 1
python worker.py list
```

The build checks both source hashes, reproduces parsed timings, requires every note to be confirmed, checks the exact pinned model config/token inventory and binds the player metadata SHA to the render job. The renderer does numerical pitch/periodicity plus energy checks in two internal windows of each sustained note. It fails on detected dropouts or mistuning rather than marking them ready. These are engineering checks, not proof of interpretation or phrasing. **Listen to each part and check against the complete reviewed score before approval.** All outputs stop at `Needs review`. If the job fails, inspect the private log and correct input or renderer; do not just bypass the check.

## 4. Prepare the player package

Once checked, explicitly `python worker.py approve JOB_ID`. Create a private `layout.json` alongside reviewed score-system PNG crops (from the same authorised source, exactly as they should appear to the choir). Format:

```json
{
  "format": "ueben-layout-1",
  "source_sha256": "<exact source SHA-256>",
  "layout_verified": true,
  "distribution_permission_confirmed": true,
  "reviewed_by": "<reviewer>",
  "systems": [
    {"file": "system-01.png", "sha256": "<reviewed PNG SHA-256>", "bar_positions": [0.08, 0.48, 0.92]}
  ]
}
```

The positions are normalised left/right bar locations in the image as expected by the existing player; each system with N bars has N+1 boundaries. Match all bars, source and visual alignment. This does not claim that a system's pixels have been semantically verified by code. Confirm the scores, audio and voicebank licences permit the intended restricted distribution; this is separate from permission to render privately.

```sh
python package_player.py --data "$UEBEN_DATA" --job-id JOB_ID \
  --metadata /private/player-metadata.json --layout /private/layout.json \
  --out /private/player.json
python publish_player.py --payload /private/player.json --receipt /private/player.json.receipt.json
```

The second command is a local validation/dry run and makes no network request. FFmpeg encodes each WAV and decodes each MP3 again to check the exact gapless sample count. PNG hashes, original metadata hash, job approval, rendered WAV hashes and bar layout counts must all match. The exact existing Site JavaScript `checkPiece` validator is invoked locally. Payloads exceeding 22 MiB are rejected; adjust reviewed image compression or audio bitrate intentionally. The payload and receipt are private. `package_player.py` requires FFmpeg and Node; they are included in the proposed container, whose build is still unverified.

## 5. Protected publication integration — not deployed

For independently sourced, non-queued pieces the existing Site `/pieces` endpoint accepts an admin upload ticket. For existing Site upload queue entries, it intentionally refused queued hashes, so we added a **proposed** `/queue-publish` route in `site-integration/worker/`. It requires both the existing upload scope and original matching per-job capability, verifies source hash, score object, existing schema and size, honours review notes and refuses duplicates. A `Publishing` claim binds the precise payload hash before a non-overwriting R2 write. If interrupted after object write, only the identical payload and matching capabilities may complete D1 status; a different payload is rejected. D1 and R2 cannot be atomically committed together; the uploaded *already approved* object may be visible behind the existing listen gate before the status updates. Inspect both on an uncertain response. Never unconditionally retry/rewrite an object. Old queue mutation now uses conditional status matching, and direct upload blocks the `Publishing` and `Needs review` statuses. Existing auth logic is retained.

The original Site source snapshot is unchanged. Before deploying the proposed files, re-open current Site source, review the exact diff, re-run the original Site tests, test isolated D1/R2 and the existing password/access gate, verify unchanged publication entries and explicitly approve cutover. No live Site, database, queue or schedule change was made. Client publication requires an explicit `--publish`, `--site` HTTPS origin and operator confirmation; queued publication adds `--queued` and will **not work until the route is safely deployed**. Enter existing short-lived tickets and job capabilities through hidden terminal prompts, never as command arguments, code, GitHub data or chat messages. The client never disables certificate verification or follows redirects. For automated deployment later use narrowly scoped secrets and separate operator/worker permissions; do not log music payloads or credentials.

## Verification record (26 December 2026)

- Actual Audiveris ran locally on an original synthetic PDF and exported one valid MXL draft, exit code zero; it was not treated as an accurate transcription or automatically used for rendering.
- Independently generated original two-note MusicXML fixture exercised all five configured speakers. Model-specific dictionary suggestions were reviewed for this simple fixture. The first run exposed a Kiiro tone dropout. Added inference-only silence context and per-sustained-note energy and pitch checks, then reran with exact locked models: 58 fingerprints and five model probes passed; ten sustained notes (two per voice) passed the new checks; all five WAVs have 88,064 samples at 44.1 kHz (1.997 s, matching the two-second timeline to within one frame).
- Technically approved the **synthetic test only**. Encoded five MP3 stems, confirmed exact decoded sample counts, attached a synthetic PNG layout and produced a 171,943-byte `Singen3000-1` payload. Exact existing player validator and local dry-run passed.
- 29 Python regression tests and 7 Node mock-storage publication tests passed (including the actual synthetic package). Protected route tests included permission checks, source mismatch, duplicate/review flags and interruption recovery. No real network publication was attempted.
- No copyrighted score or live library content was generated or uploaded. No production queue or state was modified. Fly container build, real OMR-to-reviewed score end-to-end testing, actual protected Site route deployment, and browser playback remain pending. The private synthetic test artifacts are not committed.

## GPT-first transcription decision (26 December 2026)

A local benchmark using two representative real choir scores and Audiveris 5.11.0 with legacy-capable English OCR confirmed that OMR is optional, not the unattended default. The clean four-page engraving yielded four parts × 65 measures and correct pitch/duration on a manually checked 70-note opening sample, but 17 of 260 part-measures had invalid rhythmic durations. A historic scan failed to export even after nonmusic pages and title material were removed. The benchmark did not establish full-score pitch or lyric accuracy. Musical contents and private logs remain outside Git.

**GPT-first automated route (partially implemented, not deployed):**

1. GPT-6.2 Sol drafts bar- and lane-addressed structured notation from the authorised source images, including rests, pitches, durations, ties, lyrics, divisi, and explicit uncertain readings. Retain source/page/measure references. Use bounded chunks rather than a single unbounded response.
2. Deterministic validation checks measure coverage, unique lane/event IDs, rhythmic totals, tie/link integrity, repeats and explicit part mapping. An independent GPT visual verification also checks every passage against the source; a structurally valid but wrong note is still a failure.
3. Route discrepant or ambiguous passages, plus adjacent-bar context, to GPT-6.3 Astra. Re-run structural and independent visual verification on repaired passages. Bound retries and total API token/spend budgets; never accept unresolved discrepancies as verified. Record model, token usage, decision and source SHA in private, content-minimized logs; no credentials or private music in Git or public workflow logs.
4. Convert verified structured notation into the current reviewed MusicXML and explicit mapping contract; preserve the existing score preparation, pronunciation, licensing, listening and protected publication gates. Audiveris may provide a corroborative draft when useful, but is not required.

This path can initially use the existing GPT/Work score-review workflow without API charges. Unattended API integration must remain opt-in with private scoped credentials, a dry-run/mock provider and explicit budget limits, and must not run inside the network-denied synthesis process. No API credentials, paid trial, cutover, or live publication is authorised by this documentation change.

### GPT-first implementation checkpoint

- `gpt_notation.py` implements bounded, source/crop-hash-bound chunk specs (explicit contiguous bar numbers, exact rational bar durations and lane IDs; at most 8 bars and 12 lanes), strict structured note/rest schemas, validation of exact measure coverage, durations, ties, lyrics and unresolved readings, and independent Sol/Sol passes. If either is invalid or the normalized results disagree, the same scope goes to independent Astra/Astra passes. Unresolved disagreement is blocked; agreement yields **Needs review**, never `score_verified`. No source music, actual score, audio or user credentials are in Git.
- `gpt_provider.py` provides an optional Responses API client for `gpt-6.2-sol` and `gpt-6.3-astra`, using input-token count and a bounded output cap to reserve estimated Standard USD cost before generation. It requires explicit remote-transcription consent and a run budget, keeps usage metadata, sends PNG/JPEG crops inline with `store: false`, verifies source-crop SHA, only contacts the fixed HTTPS endpoint, does not follow redirects, never logs the secret or source image, and does not retry transport errors automatically. Estimates are not a guarantee of billed spend; configure an appropriate API project budget too. The token-count request also sends the input image. The API provider is **not** wired into Fly's current runtime, CI deployment or live queue. No live API call has been made.
- 14 new offline unit tests passed (agree/escalate/block, uncertain notes, duration/lane/tie errors, permissions and integrity check, no generation when budget exceeded, usage accounting and ambiguous failure reservations). They use original synthetic mocks and do not establish GPT visual accuracy. From `ueben3000/`, run `python -m unittest discover -s tests -p test_gpt_transcription.py -v`.
- PDF rasterisation, score-wide stitching, cross-chunk tie checks, normalized MusicXML and mapping generation, and the synthetic renderer handoff are now implemented below. Live model accuracy, complete-score visual review and production queue integration remain pending. Keep the existing queue and two-pieces-per-five-hours automation untouched until cutover approval.

### PDF-to-renderer handoff (26 December 2026)

`gpt_layout.py` proposes source-page system/bar crops from a provided, authorised PDF using paired Sol readings and Astra escalation, with conservative bounding-box agreement. It is an opt-in API path and still needs verified basic score metadata (title/composer, tempo, vocal lane IDs, source octave offsets, ignored source lanes and first bar label). Its manifest proposal deliberately has `source_reviewed_for_transcription: false`, `source_scope_complete: false` and no dynamics marks. Review the original PDF against every proposed scope, check all bars/voices, confirm octave conventions and provide reviewed dynamics before enabling preparation. It cannot mark itself approved. More complex notation and ambiguous/repeated/missing bars fail closed. Five new local mock/layout tests passed, including actual rasterisation and refusal to prepare an unapproved proposal; not tested with a live API or deployed to Fly yet.

`gpt_score.py` validates the reviewed manifest, rasterises supplied PDF pages via Poppler, creates private high-resolution PNG crops with Pillow, binds source and crop hashes, runs the bounded paired transcription, and stitches only complete matching scopes with matching cross-boundary ties. It converts the draft to normalized sounding-pitch MusicXML (explicit reviewed octave offsets) and the existing mapping schema, then exercises the existing score parser. No notes are invented for gaps. This is not a page-engraving replacement; repeats, ornaments, multi-verse and variable tempo require source-specific review and explicit normalization. The assembled draft remains explicitly unreviewed with render permission false; the existing score_prepare review and pronunciation gates are unchanged.

Example private workflow (only enable remote calls with permission and budget):

```sh
# Optional if a reviewed manifest already exists:
python gpt_layout.py --source /private/score.pdf --scope /private/scope.json \\
  --out /private/layout-proposal --allow-remote --budget-usd 1 --max-calls 12
# Review manifest-proposal.json, correct crops and bar metadata, supply marks and confirm scope.
python gpt_score.py prepare --source /private/score.pdf --manifest /private/reviewed-manifest.json \\
  --out /private/prepared
python gpt_score.py transcribe --prepared /private/prepared --out /private/transcription \\
  --allow-remote --budget-usd 1 --max-calls 24
python gpt_score.py assemble --prepared /private/prepared --run /private/transcription \\
  --out /private/assembled
# Continue with the existing score_prepare draft/build (DO NOT bypass score review).
```

A successful **one-shot private Fly integration test** ([run 51996844987](https://github.com/gadje/singen3000/actions/runs/51996844987)) ran all 22 routing/PDF tests in the code-only image with network disabled and no credentials. It rendered an original two-note technical PDF via two source crops, four *mock* GPT responses, a five-lane MusicXML draft, independent fixture checks and the existing verified pronunciation compiler. Then the actual pinned DiffSinger models rendered five stems with all ten sustained-note pitch checks passing in 10.3 seconds. The empty staging queue was preserved and the machine stopped. No real API call or published piece was involved. This test proves the plumbing, **not** GPT visual accuracy. The layout proposal was added after the image build, so the five extra layout tests are local only (27 tests total across both stages).

Next gate: explicitly opt into a small paid API trial on an original fixture with a narrowly scoped `OPENAI_API_KEY` stored as a GitHub repository secret for the isolated test. Do not copy it into the synthesis app, public CI logs, repository files or chat. Benchmark live Sol/Astra against verified source content, optionally compare Opus using a separate consented provider/key, and retain only agreed, independently reviewed passages. Confirm per-score cost and project billing limits; no provider substitution or live publication without approval.

### Live API trial blocker (26 December 2026)

- [Live trial](https://github.com/gadje/singen3000/actions/runs/51998986097) engraved an original two-bar SATB score using LilyPond (not real library material); all 27 offline tests passed. The first generation request returned HTTP 429; no completed model output or visual accuracy result was obtained. Estimated worst-case reservation was $0.088776, not a confirmed charge.
- [One bounded text-only diagnostic](https://github.com/gadje/singen3000/actions/runs/52004044122) identified the exact API error `credit_balance_exhausted`. The user-set $2 limit is not a funded credit balance; check the paying organisation of the project key. No completed generation, no automatic retry, no production queue or publication changes. Safe error identifiers are now allowlisted without logging API response bodies, credentials or score content. Wait for the user to confirm funding; preserve the $2 limit and the $1 estimated test application budget.

### Funded live visual transcription results (26 December 2026)

- The user confirmed the API balance was funded. [First live funded trial](https://github.com/gadje/singen3000/actions/runs/52004676388) succeeded on an original two-bar, four-stave SATB engraving (22 pitched events, 1 rest, 21 lyric syllables, 2 tie flags). Sol's first reading failed the pitch syntax validator; both independent Astra readings were structurally valid and matched every reference event, and the paired Sol layout check proposed the correct two-bar grid. Four parts assembled to unreviewed MusicXML and passed the existing parser. The five generation calls used 17,105 input and 4,401 output tokens in total, estimated Standard cost $0.194602. No live source scores or audio published.
- To avoid format-only escalation, add the explicit ASCII scientific-pitch grammar to the structured schema and instructions. Do not repair ambiguous or missing pitches. [Second Sol-only trial](https://github.com/gadje/singen3000/actions/runs/52005084546) reproduced every reference event in both independent Sol passes, with 7,206 input and 2,916 output tokens, estimated $0.043572. No Astra or layout call on retest. Both trials estimated $0.238174 total; no more paid calls in this turn. A new pitch-format regression and all 28 GPT tests passed locally.
- This confirms API connectivity, routing, cost accounting and accurate reading **on one small clean synthetic engraving only**. More complex, condensed, scanned and multi-page scores need evaluation on authorised supplied material; do not extrapolate the two-bar cost or 100% accuracy to full works. Neither run automatically approved score, pronunciation, audio or distribution; the existing renderer's synthetic handoff had already passed. Keep the $2 API cap and production queue/site/schedule unchanged. The next gate is a representative user-supplied authorised PDF, followed by isolated end-to-end publication bridge and authenticated production queue design. API keys stay separate from the network-denied synthesis app.
