# Reviewed native render input v2

The input is a private JSON document prepared **only from an authorised user-provided or otherwise eligible score**, with the complete transcription and pronunciation checked. The input review flags are an operator attestation, not evidence that the worker itself verified the original score or any distribution rights.

| Field | Meaning |
| --- | --- |
| `schema_version` | `2` |
| `synthesis_profile` | `choir-d3-native-variance-2026-12-27` |
| `title` | Private queue label |
| `source_sha256` | SHA-256 of exact source file (64 lowercase hex characters) |
| `score_verified`, `render_permission_confirmed` | Must both be true |
| `reviewed_by` | Operator/reviewer identifier |
| `sample_rate`, `hop_size` | 44100 and 512 |
| `frames_total` | Common piece timeline, in frames, inclusive of rests and tail; 1–103360 |
| `bar_frames` | Reviewed increasing absolute bar starts, including 0 and final frame |
| `parts` | 1–12 distinct part objects (`S`, `S1`, `S2`, `A`, `A1`, `A2`, `T`, `T1`, `T2`, `B`, `B1`, `B2`) |

Each part supplies `part` and `syllables`. Each syllable supplies the explicitly reviewed canonical English-model `phonemes` (without the `en/` inventory prefix), `nucleus` (zero-based first vowel or reviewed single humming m), `language: "en"`, and `notes` (one or more contiguous, reviewed note objects with absolute `start_frame`, exclusive `end_frame`, sounding MIDI `midi`, and optional reviewed linear `gain`). Rests follow naturally from gaps between syllables. Review melismas as a single syllable with multiple notes rather than inventing additional consonants or words. No lyric strings, fixed phoneme durations, explicit framewise f0, or legacy padding are accepted in v2. English-model phones are the approved profile's supported language inventory; other-language use is blocked until explicitly reviewed and verified, not silently mapped. Unsupported or unmapped phones, overlapping grids and unreviewed syllables fail closed.

The worker uses the exact native bank's duration, pitch and (when required) variance predictors, preserves the approved D3 pitch restraint and consonant timing, and retains the reviewed bar/score timeline. Long phrases use complete syllable windows, a strict 35-second context cap, target 27 seconds, up to two complete neighbouring syllables, and a complementary 110ms crossfade where possible; otherwise the job fails closed. It applies the approved score-aware rest-only cleanup and voiced level matching. All installed graph fingerprints are checked against the exact locked bank archives. The legacy timeline format v1 remains parseable only for historical records; enqueue, render, approval and packaging reject it rather than silently using the old renderer.

The worker writes one aligned PCM stem per part. The report binds the native profile, score job, exact voicebank identity, native duration and pitch calls, actual variance parameter calls/fingerprints, score-aware rest cleanup, sample count, peak and gain, and WAV SHA-256. A passed probe and aligned samples are **technical** verification only. Short voiced notes require listening review; the original score, lyrics, player metadata, quality and publication rights must still be reviewed separately.

`smoke_job.py` creates a complete original two-note technical test that exercises all five preferred speakers without using a choir score. Run `worker.py --data /private/data verify-native` on a verified installation with the original archives retained in `/private/data/archives` to exercise the actual worker. This must pass on the existing persistent staging volume before production cutover.
