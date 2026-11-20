# Round 8 evaluation protocol (pre-registered 2026-11-19, before any round-8 dataset existed)

Frozen baseline: 4ab9884c0584ee9e841b5e677734f96e0fa89d03 (tag r8-start-4ab9884). Annotation: AUTHOR_SPEC_R6.md +
AUTHOR_ADDENDUM_R7.md + AUTHOR_ADDENDUM_R8.md (guidelines R8.1). blind7 measured c5c0609 and is never presented as an
evaluation of anything changed after c5c0609.

## Sets
| Set | Author | Role | Who may read items |
|---|---|---|---|
| dev20 meetings (30) | A8-md20 | meeting development | engineers, coordinator |
| dev20 negotiations (40), dev20 questions (90) | A8-nd20 | negotiation / Ask development | engineers, coordinator |
| val21 meetings (24) | A8-mv21 | meeting-extraction validation | nobody until its single scoring |
| val21 negotiations (30) | A8-nv21 | negotiation validation | nobody until its single scoring |
| val21 questions (90) | A8-qv21 | Ask routing + grounding validation | nobody until its single scoring |
| xv21 meeting series (≈24 meetings, ≥ 24 cross-meeting entries) | A8-xv21 | cross-meeting lifecycle validation | nobody until its single scoring |
| blind8 meetings (30) | A8-bm8 | independent evaluation | nobody, ever (aggregate only) |
| blind8 negotiations (25), blind8 questions (60) | A8-bn8 | independent evaluation | nobody, ever (aggregate only) |
| dev2–dev19 (dev19 was spent and diagnosed in round 7) | earlier | development | engineers, coordinator |
| blind4, blind5, blind6, blind7 | earlier | sealed | nobody |
Authors are independent subagents that read only the spec, the R7 and R8 addenda and the seed data block. Validation and
blind files live outside the repository until their single scoring; SHA-256 checksums are recorded when authoring ends.

## Annotation conventions applied to older development fixtures
R8.1 rule 11 (a product only identified is PENDING) differs from two development expectations written as
"NEGOTIATING decision=no": dev13n20 SPC-CHL and d18-n21 SPC-CHL. They are applied as listed test-code overrides with the
reason (fixtures are never edited); sealed sets are never overridden; historical result records are not rewritten.
Rules 12/13 (quantity without a price) agree with every existing development fixture (en-27, d18-n31: no commitment ->
decision=no; dev13n18: both sides committed -> decision=yes); the extractor, not the fixtures, disagrees.

## Scorer
`scratchpad/r8/score_r8.py` (derived from score_r7.py; same evaluators: test_sunday_meetings_eval.evaluate,
test_sunday_kirana_fixtures.evaluate, reasoning.classify / reasoning.ask). Aggregate output only for held-out sets.
- Meetings: decision/action/conditional/blocker/open-question P/R/F1 with numerators and denominators; withdrawn still
  current; invented owners/deadlines; abstention: share of `abstain` lines on which nothing was extracted; clarification
  recall on `clarify` lines; per language and per script (native-script meetings vs romanised only); 95% meeting-level
  bootstrap (5000 resamples, seed 8), Wilson for proportions.
- Negotiations: pass count; AGREED precision/recall; PENDING/NEGOTIATING/CANCELLED state accuracy per expect line;
  number-role errors (a number labelled qty, qty_rejected, change_due, payment, time or other that the engine binds as a
  price); duplicate transactions per product; per language, per script, per kind; Wilson; exact McNemar on paired cases.
- Cross-meeting (xv21 and the cross entries of dev/blind meeting sets, through the real API pipeline on a throwaway
  database): a link counts as SUPPORTED when the earlier decision's lifecycle changes as the entry's effect requires and
  points at the right earlier line; UNSUPPORTED when an earlier decision's state changes without a matching entry, for an
  `unrelated` entry, or on the wrong earlier line; also withdrawn-still-current and clarification items for `clarify`.
- Ask: routing accuracy (intent and scope as in round 7), confidently-wrong count, behaviour accuracy
  (answer/clarify/refuse), and grounding violations on answered questions through the API: an untraceable figure, cited
  evidence outside the caller's business, any database change, a refuse-item not refused.

## Development baseline
dev20 scored ONCE on 4ab9884 (rules-only and default) before any round-8 logic change is evaluated; sent to engineers.

## Validation merge rules (base 4ab9884 and the frozen candidate scored once each, same sitting; rules-only primary,
## default mode must not violate any precision/safety condition)
- Meetings candidate (val21 meetings): decision P ≥ base, action P ≥ base, withdrawn still current ≤ base, invented
  owners = 0 and invented deadlines = 0, decision R ≥ base and action R ≥ base, AND (decision F1 > base OR action F1 >
  base).
- Kirana candidate (val21 negotiations): pass > base, AGREED precision ≥ base, number-role errors ≤ base, duplicate
  transactions ≤ base, and no language loses more than one case.
- Cross-meeting candidate (xv21): unsupported links ≤ base, supported links > base, withdrawn still current ≤ base,
  and xv21 decision precision ≥ base.
- Ask candidate (val21 questions): routing ≥ base, confidently wrong ≤ base, grounding violations ≤ base and = 0, AND
  (routing > base OR grounding violations < base).
- A candidate that fails is NOT merged in this round; its validation set is then spent (no iteration on it); the branch
  is kept as a documented experiment. Lifecycle-only changes merge on their tests and must leave every validation
  number unchanged in the integrated rescoring (report only).

## blind8 (once)
After merging, the integrated candidate is frozen (hash recorded here BEFORE scoring). Checksums verified. One fresh
database. Configurations, each scored exactly once: (1) integrated, no model artifacts; (2) integrated, artifacts
present (default; meeting proposer off); (3) integrated, SUNDAY_EMBED=off; (4) base 4ab9884, no artifacts (reference).
A target passes only if the configuration-1 point estimate meets it; intervals reported alongside. Nothing is changed in
response and blind8 is not scored again.

## Amendment (2026-11-21, before any engineer started; no threshold changed)
dev20 negotiations and dev20 questions were never produced (author stopped by an API safeguard). Kirana/Ask development
uses dev10–dev19. Validation sets, blind8 and all merge rules are unchanged.

## Frozen integrated candidate (recorded 2026-11-21T02:32:00+05:30, BEFORE blind8 scoring)
Commit 85fb83ac5df36d81d58546051c7063c746bd6739 (tag r8-frozen-85fb83a) = 4ab9884 + r8/kir8 (73d9dfc). Not merged: r8/meet8 (failed earlier blind floors),
r8/link8 and r8/ask8 (failed their validation rules). blind8 manifest = BLIND8_SHA256.txt (verified next). Scorers
score_r8.py and score_cross_r8.py unchanged since the round-8 baselines. One fresh DB (sunday-agent-b8, port 54465).
