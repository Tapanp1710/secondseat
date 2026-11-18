# Kaira: validation readiness checklist

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **These tests have NOT been performed. No real participant has been recorded. Results must not be claimed until
> they are performed** with consenting participants and the filled-in sheets exist. All thresholds referenced here are
> **proposed** until the owner confirms them in writing.

Use this in order. Every "Ready" item was verified by automated tests on synthetic data; the "Validate" column is what
only real use can prove. Record results (date, device, outcome) next to each item.

## A. Before the first real session
- [ ] Credentials entered (ENVIRONMENT_SETUP.md); `python scripts/env_check.py --env-file .env.production --production` passes.
- [ ] Deployed per FINAL_DEPLOYMENT_GUIDE.md; `scripts/smoke_sunday.py <web url>` passes.
- [ ] Real business created with `scripts/create_sunday_business.py` (labelled live, not demo), catalogue with local-language aliases.
- [ ] Sarvam usage limit set in the Sarvam dashboard.
- [ ] Consent: customers are told the counter is recorded for bookkeeping; the consent box is ticked per conversation.
      Scripts (English, Hindi, Telugu; the translations still need native-speaker review), counter notice, opt-out and
      consent log: acceptance/KIRANA_CUSTOMER_CONSENT.md. Meetings: signed forms, acceptance/WOVENWHALE_CONSENT_FORM.md.
- [ ] Retention period decided and written into the consent texts; a separate test business created so test data can
      be removed afterwards (acceptance/DATA_HANDLING.md).
- [ ] Owner has confirmed (or changed) the proposed thresholds: KIRANA_REAL_WORLD_VALIDATION.md §4a and
      WOVENWHALE_REAL_WORLD_VALIDATION.md "Pass criteria".
- [ ] Printed: scenario sheets, error forms, reconciliation sheet, results / scoring sheets (acceptance/README.md).
- [ ] Backups: daily `pg_dump` or a paid plan before real data accumulates.

## B. Kirana (counter)
| Step | Ready (automated evidence) | Validate in the shop |
|---|---|---|
| Sign in on the shop phone, select the business | browser tests 2a/2b | phone browser, session survives app switching |
| Enrol shopkeeper voice (15–30 s) | speaker tests; demo enrol test | quiet and noisy enrolment; re-enrol if wrong |
| Start counter capture, mic permission | mic-denied, failure-mode tests | phone mic, background noise, screen lock |
| Telugu / Hindi / English / code-mixed speech → transcript | Sarvam mock tests (34), multilingual extractor (111) | real Sarvam accuracy per language; latency per segment |
| Speaker roles (shopkeeper / customer / unknown) | synthetic eval: 0 false shopkeeper IDs, 0 shopkeeper→customer | real voices; count wrong labels |
| Negotiation → agreed price | 321 extractor tests incl. 14 scenarios, time-word and discount-refusal traps | real phrasing; list missed or wrong agreements |
| Pending decision → confirm / edit / reject / defer | integrity tests, browser tests 4–7 | shopkeeper understands the card; time to confirm |
| Stock and revenue change only after confirm, exactly once | integrity + e2e intelligence test | spot-check stock counts at day end |
| Memory and answers | memory engine (14), reasoning (12), e2e | "what needs my attention today" is useful |
| Operations: reports, PO drafts, reminders | actions (18), e2e | owner finds drafts useful; nothing is ever sent |
| Notifications | proactive tests, e2e | not too many; cooldown feels right (tune in Operations → Alert settings) |

## C. WovenWhale (meetings)
| Step | Ready | Validate |
|---|---|---|
| Live meeting capture or WAV upload | meeting tests; upload limits (5 min / 25 MB) | real meeting rooms, laptop mic |
| Diarised upload ("Speaker 1/2…") | batch mock tests | real Sarvam batch output; speaker split quality |
| Summary, decisions, action items, owners only with evidence, deadlines | meeting extraction tests | precision/recall against a human-written summary |
| Cross-meeting memory, "open action items" | memory/reasoning tests | answers match what the team remembers |

## D. What to measure (write down numbers, not impressions)
Tools (Phase 2): `scripts/sarvam_probe.py` (one authenticated Sarvam check) and `scripts/validate_recordings.py`
(consented recordings → WER/CER, speaker confusion, price/quantity/product accuracy, false sales); protocol and pass
criteria in KIRANA_REAL_WORLD_VALIDATION.md.
- Transcription: words wrong per 100 for each language; segments lost.
- Speaker identification: shopkeeper turns labelled customer (must stay ~0), customer turns labelled shopkeeper (must stay 0).
- Negotiation: agreed price correct / wrong / missed per 20 negotiations.
- Latency: speech end → transcript on screen; confirm → stock updated.
- Cost: Sarvam requests and audio seconds per day (`GET /api/sunday/b/{biz}/live/usage`).

## D2. After the tests
- [ ] Kirana pass/fail sheet signed (acceptance/KIRANA_RESULTS_TEMPLATE.md §3); reconciliation app gaps all 0.
- [ ] WovenWhale scoring summary signed (acceptance/WOVENWHALE_SCORING_SHEET.md §4) after two-reviewer comparison.
- [ ] Recordings and manifests deleted; test business removed or retention applied; deletion dates on the consent logs.
- [ ] `git status` shows no `.wav`/`.m4a`/manifest/scan before committing; only anonymised numbers are added to the
      `*_REAL_WORLD_VALIDATION.md` results sections.

## E. Stop conditions
Stop and file a defect if any of these happen: a sale recorded without a confirmation; stock or revenue changed twice;
another business's data visible; a customer voice labelled as the shopkeeper; a transcript shown as live when it came
from a recording or the development adapter; an old confirmation completing a revised price; a "Not agreed" quoted
price becoming a sale without an explicit confirmation; an invented owner, deadline, decision or speaker identity in a
meeting; Kaira speaking to a customer.
