# Next action
1. Get an external review of iterations 1–4 (ChatGPT channel; reports in `reports/`). Address its findings.
2. Recommended iteration 5 (no new broad features):
   - audit meeting creation and mode/consent (security finding S13);
   - surface the room-permission reason in the UI;
   - extend the deterministic contradiction checks to quantities (e.g. units), with the same unresolved/superseded model;
   - a physical-device voice test (`docs/VOICE_DEVICE_TEST.md`).
3. Production rollout plan for migrations 0010–0013 (review, staging rehearsal on a disposable database, then explicit approval); then a PR from `feat/org-colleague`. Do not merge or deploy without authorisation.
