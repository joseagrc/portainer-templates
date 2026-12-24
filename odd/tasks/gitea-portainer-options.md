# Gitea configuration in the Portainer form
Branch: feat/gitea-portainer-options. Local-only; delivery strategy: ask-on-risk. Runner: Python unittest, Compose config, offline config CLI (no deployment).
## Specs
- S1: «agrega todas las opciones al template con ayuda y ejemplos.»
- S2: «Si un campo queda vacío, conserva el valor predeterminado de Gitea.»
- S3: «No publiques ni despliegues todavía.»
## Tasks
- T1 (S1): inventory the pinned version, generate fixed configuration fields, handle extensible names; inline, verified (same feature work unit).
- T2 (S2–S3): apply only explicit values, test preservation of existing settings and stack contracts, document limits; inline, verified (same feature work unit).
## Log
- L1: «Sí, usa gpt-6.1-terra para la verificación de solo lectura y luego agrega todas las opciones al template con ayuda y ejemplos. Si un campo queda vacío, conserva el valor predeterminado de Gitea. No publiques ni despliegues todavía.»
- Read-only verification: upstream app.example.ini contains duplicate examples and parameterized sections. The official entrypoint persists overrides in app.ini. Prior catalog tooltip edits predate this feature and must not be reverted.
- Evidence: missing form/forwarding tests initially failed. All 16 repository tests, generation drift check, offline rootless probe, Compose validation (71 templates) and Traefik validation passed. Independent read-only verifier found no blockers. No live service or Portainer deployment.
- Risk: items 2 and 5 (operator-provided secrets and container initialization). Revert the feature work unit to remove the form and wrapper; retain a full backup of the config volume before any live use. External Engram mirror unavailable.
