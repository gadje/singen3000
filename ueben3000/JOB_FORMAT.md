# Reviewed render input v1

A private JSON document prepared **only from an authorised user-provided or otherwise eligible score**, with the complete transcription and pronunciation checked. Phase 2 provides an optional local Audiveris draft step and a conservative reviewed MusicXML adapter; see [SCORE_WORKFLOW.md](SCORE_WORKFLOW.md). The input review flags are an operator attestation, not evidence that the worker itself verified the original score or any distribution rights.

| Field | Meaning |
| --- | --- |
| `schema_version` | `1` |
| `title` | Private queue label |
| `source_sha256` | SHA-256 of exact source file (64 lowercase hex characters) |
| `score_verified`, `render_permission_confirmed` | Must both be `true` |
| `reviewed_by` | Operator/reviewer identifier |
| `sample_rate`, `hop_size` | 44100 and 512 |
| `context_padding_frames` | Optional silent inference-only padding, cropped out of the timeline (0–64 frames; adapter uses 18) |
| `frames_total` | Common piece timeline, in frames, inclusive of rests and tail; 1–103360 |
| `parts` | 1–12 distinct part objects (`S`, `S1`, `S2`, `A`, `A1`, `A2`, `T`, `T1`, `T2`, `B`, `B1`, `B2`) |

Each part has `part` and `phrases`. Each phrase specifies `start_frame` (zero-based absolute frame on common timeline), `phonemes` (exact tokens from the assigned model), `durations` (positive integer frames for each phoneme), `f0_runs` (`[frame_count, frequency_hz]` pairs that exactly fill the phrase; zero for unvoiced frames), and `language_ids` (one verified model-specific ID per token; `null` only for voices without language inputs). Use the model's actual phoneme and language mappings rather than inventing tokens. Each phrase is at most 3000 frames (~34.8 seconds). Phrases in one part must not overlap. Include the intended phoneme transitions and silence within each phrase. Gaps between phrases are silent; the worker does not infer context or crossfade on its own. Verify phrase boundaries and pronunciation by listening. If a voice requires a language ID and none is supplied, inference fails closed.

The worker builds a common-duration timeline and writes one PCM stem per part. `report.json` records the selected voicebank, sample count, peak and attenuation, and WAV SHA-256. A passed probe and aligned samples are **technical** verification only. The original score, lyrics, library player metadata and publication rights must still be reviewed separately.

`smoke_job.py` creates a complete original two-note technical test that exercises all five preferred speakers without using a choir score.
