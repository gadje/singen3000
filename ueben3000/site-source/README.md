# Live Site — code-only snapshot

Recovered 26 December 2026 from the latest available Site Git checkout, commit `b0809e0d95cfcb40ae91101b172d622868f3a551`.

This is a read-only reference backup of the project-specific reusable exercise UI, singing/playback logic, template/build transformations, and existing Worker access, queue and player validation logic. It is not a standalone or deployable copy of the live website. No source was pushed back to Sites.

Deliberately excluded: `music/` (includes embedded scores, audio and generated piece HTML), the generated sealed files and manifests, logos, site-specific identity, keys, credentials, database data, npm dependencies and platform build scaffolding. The package descriptor is saved for reference, not an installed environment. The existing `seal` and member template scripts expect the omitted private inputs. Some generic scripts reference their names but do not contain their musical material.

Before a future full frontend migration, extract a score-agnostic player template, reproduce the protected access controls and source/asset handling, and pass the existing playback and upload tests with appropriately authorised private fixtures. Do not use this snapshot to deploy the current library publicly or remove existing authentication.
