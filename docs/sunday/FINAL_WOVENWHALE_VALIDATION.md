# Sunday: final WovenWhale validation

Date 2026-11-16. WovenWhale is the demo meeting business inside Sunday. Evidence types are kept apart:

- **Tested in code**: unit, API and browser tests on an isolated local Postgres.
- **Synthetic**: hand-written meeting transcripts and synthesised speech.
- **Real-world**: **none.** No real meeting has been recorded, and no participants have consented. Sarvam diarisation is
  mocked; live Sarvam accuracy is **not verified**.

## R6. Round 6: policy-only meeting changes, held-out blind6 (latest)

- **Shipped**, all owner-policy driven:
  - vague deadlines kept verbatim as `due_text`, never dated or overdue, including Hindi and Telugu script (migration 0039);
  - blockers and dependencies with evidence and links; blocked tasks never open or overdue;
  - precision-side owner fixes: no owners from participation, quoted refusals, phone asides or attendance;
  - an evaluator that scores `due_text` and blockers.
- **Not shipped:** the optional recall rules, by the owner's decision (local branch `r6/meet6`).
- **blind6 (held-out, scored once):**
  - decisions P 0.667 [0.50, 0.83] / R 0.294 [0.19, 0.40]; actions 0.850 / 0.718;
  - withdrawn current 2; invented owners 0, deadlines 0;
  - conditional 6/9 (no false positives); blockers 4/14 (no false positives).
- **Targets not met:** decision P/R, action P/R and withdrawn-current.

## R5. Round 5: conditional decisions, learned proposer, held-out blind5

- **Conditional decisions** (`conditional.py`, migration 0038), owner policy:
  - recorded with the condition verbatim, the consequence and the speaker; never accepted;
  - dependent tasks are blocked;
  - accepted only when a line states the condition is met **and** commits, with that evidence, in the same meeting or a
    later one;
  - failure and withdrawal are recorded;
  - ambiguous confirmation → needs clarification; satisfaction is never inferred;
  - redaction reverts a confirmation.
  - English, Hindi, Telugu and code-switched tests, plus a browser test.
  - blind5: P 1.000 (8/8), R 0.889 (8/9).
- **Learned dialogue-act proposer** (`meeting_classifier.py`, `MEETING_CLASSIFIER.md`): evaluated and opt-in (off by
  default), because it lowered held-out precision.
- **Extraction performance:** six quadratic passes removed, with byte-identical output (299 comparisons).
  - 1,000-utterance meetings: median 864 ms (mixed) and 220 ms (repetitive), down from 1,250 and 890 ms.
- **blind5 (held-out, scored once):**
  - decisions P 0.783 / R 0.429; actions 0.850 / 0.654;
  - withdrawn current 0; invented owners 0, deadlines 1; open questions P 0.296 / R 0.615.
  - **Targets not met.**

## R4. Round 4: acceptance gap closure

- New decision acts in `meeting_extract.py`, in English, Hindi and Telugu:
  - announced plans (first-person-plural future with a business verb, Hindi "-enge", Telugu "-stunnam/-stam");
  - revisions by whoever stated or accepted the decision ("21 days instead of 30", "₹80,000 nahi", "80 kaadu");
  - status-quo reverts ("phir rehne do … pehle ki tarah"), which withdraw the earlier decision and cancel its tasks;
  - short and anaphoric agreements ("let's do that", "ade cheddam");
  - named Hindi/Telugu imperatives as actions, and more relative deadlines.
- QA removed false decisions from reported speech, jokes, hopes and meeting logistics.
- Results (decision P / R):

  | Set | Before | After |
  |---|---|---|
  | blind3 (now development data) | 0.917 / 0.647 | 1.0 / 1.0 |
  | dev5 | 0.895 / 0.773 | 1.0 / 1.0 |
  | dev6–dev9, first unseen score | — | recall about 0.40 |
  | **blind4 (held-out)** | **0.833 / 0.147** | **0.895 / 0.500** |

  - blind4 actions: 0.895 / 0.607 → 0.900 / 0.643.
  - blind4 open questions: 0.778 / 0.778 → 0.833 / 0.556 (recall fell).
  - Withdrawn decisions current: 1 → 0. Invented owners and deadlines: 0.
- **Targets not met:** decision recall 0.80, decision precision 0.90 and action recall 0.90 on held-out text.
  Rule-based extraction levels off around 0.40–0.50 recall on new authors' phrasing (FINAL_PRODUCT_STATUS.md §4).
- Meeting extraction is about 1.8× slower: 0.4 s per 1000 utterances.

## R3. Round 3: final product completion

**Architecture.** Decision extraction now has two stages:
1. Each sentence gets a dialogue act: question, reported speech, injected command, withdrawal, correction, decision,
   agreement (with or without new content), acknowledgement, rejection, counter-proposal, proposal or statement.
2. A state machine links these acts to decision candidates by adjacency, topic and value overlap.

Each decision has a lifecycle: **proposed → accepted | rejected | withdrawn | superseded | needs_clarification**.

**Storage (migration 0034).** Each decision stores its status, all evidence lines (with timestamps where available)
and what it supersedes or is superseded by, including across meetings.

**Cross-meeting policy.** A later meeting supersedes an earlier decision only with explicit change or withdrawal
wording and at least two shared topic words.

**What counts as current.** Only accepted, non-superseded decisions are current. Memory, Ask, overdue actions and
reports use only these. Withdrawn and superseded decisions stay visible as history, labelled.

**Consent withdrawal.** One meeting can be redacted (`…/redact`). Its words are removed everywhere they were copied,
while statuses, owners, dates and numbers are kept.

**Measured (synthetic only).**

| Set | Decisions P / R | Actions P / R | Withdrawn kept | Invented owners / deadlines | Kind |
|---|---|---|---|---|---|
| dev, dev2, dev3, dev4 | ≈ 1.0 / 1.0 | 1.0 / 1.0 | 0 | 0 / 0 | written alongside the code |
| Held-out (8) | 1.000 / 1.000 (was 0.875) | 1.000 / 0.857 | 0 | 0 / 0 | aggregate only |
| Independent dev5 (30, outside author): first pass | 0.700 / 0.318 | 0.929 / 0.684 | 2 | 0 / 0 | honest estimate before tuning |
| dev5 check third (10 meetings, 7 decisions) | 0.333 / 0.143 → 0.500 / 0.286 | 1.0 / 0.600 → 1.0 / 0.667 | 2 → 2 | 0 / 0 | tiny sample |
| **Round-3 blind (20, never read)** | **0.333 / 0.176 → 0.917 / 0.647** | **0.929 / 0.897 → 1.000 / 0.931** | **5 → 1** | **0 / 0** | the honest measure |

**Targets.** Decision precision ≥ 0.90 is met. Action items ≥ 0.90 / 0.90 are met. **Decision recall ≥ 0.80 is not
met (0.647).** **One withdrawn decision is still current** (target 0). Owners and deadlines are never invented on any
set.

Real-world validation: **not performed**. Protocols are in `docs/sunday/acceptance/`.

## 0. Update after the final engineering hardening round

- New rules: ratified decisions ("I agree", "sounds good, let's do it": the decision is recorded on the proposal with the
  agreeing line as evidence), settling phrases ("the plan is settled", "it's final", "yahi final hai"),
  withdraw-and-replace ("forget that, we're switching to …"), bare imperatives owned only by the person addressed by name,
  Hindi/Telugu commitments and requests ("bhej do", "kar dunga", "pampistanu", "ivvandi").
- Five kinds are kept apart: proposal, open question, action item, decision, withdrawn decision. Migration 0031 stores
  proposals and withdrawn decisions, and the meetings page shows them in their own sections. They never reach memory,
  Ask or overdue lists.

| Set | Decisions P / R | Actions P / R | Deadlines P / R | Invented owners / deadlines |
|---|---|---|---|---|
| Dev (24 meetings) | 1.000 / 0.933 (unchanged) | 1.000 / 1.000 | 1.000 / 1.000 | 0 / 0 |
| New dev (17 meetings, written before the fixes) | 0.000 / 0.000 → 1.000 / 0.933 | 1.000 / 0.419 → 1.000 / 1.000 | 1.000 / 0.917 → 1.000 / 1.000 | 0 / 0 |
| Held-out (8, never read) | 1.000 / 0.625 → 1.000 / 0.875 | 1.000 / 0.714 → 1.000 / 0.857 | 1.000 / 0.889 → 1.000 / 0.909 | 0 / 0 |
| **Blind (12, separate author)** | **0.333 / 0.100 → 0.600 / 0.300** | 1.000 / 0.724 → 1.000 / 0.931 | 1.000 / 0.824 → 1.000 / 0.905 | 0 / 0 |

The blind decision recall (0.30) is the honest estimate for unseen phrasing and the weakest number in the product. It
misses withdrawals phrased without a known cue, agreements that add content, and Hindi/Telugu settlement phrases; two
withdrawn decisions are still kept as decisions there. Open questions on the blind set: precision 0.786 (three plain
status questions), recall 1.0. A tolerant scoring that also accepts the agreeing line for a ratified decision gives the
same numbers.

## 1. Workflow

| Step | Status | Evidence |
|---|---|---|
| Meeting audio input: upload | COMPLETE LOCALLY | `test_sunday_meetings_pipeline` |
| Meeting audio input: live chunks | COMPLETE LOCALLY | `test_sunday_meetings_live` |
| Typed meeting lines | COMPLETE LOCALLY | browser `workflows.spec` |
| Audio validation: not WAV, MP3, bad RIFF, header-only, 8-bit, 3 channels, 96 kHz → 422; > 300 s → 413; > 25 MB → 413; wrong type → 415; silent/empty → 422 no_speech | COMPLETE LOCALLY | pipeline tests (the transcriber is never called) |
| Truncated WAV decodes its complete frames (was HTTP 500) | COMPLETE LOCALLY | `test_truncated_wav_decodes_its_complete_frames_instead_of_a_500` |
| Transcription: local faster-whisper | COMPLETE LOCALLY | upload test on synthesised Windows speech |
| Transcription and diarisation: Sarvam | BLOCKED BY EXTERNAL DEPENDENCY | mocked batch job; needs a key |
| Speaker attribution: never invented ("Unknown speaker" without diarisation or enrolment; "Speaker 1/2" from diarisation) | COMPLETE LOCALLY | pipeline tests |
| Transcript timestamps increase, never overlap, within 300 ms of the speech | COMPLETE LOCALLY | pipeline tests |
| Meeting summary (rule-based) | COMPLETE LOCALLY | extractor tests |
| Decision extraction: confirmed vs proposal, hedge, past reference, reversal | PARTIALLY COMPLETE | held-out recall 0.625 (section 2) |
| Action items | PARTIALLY COMPLETE | held-out recall 0.714, precision 1.0 |
| Owners only when stated; deadlines only when stated, resolved against the IST meeting date | COMPLETE LOCALLY | 0 invented owners and deadlines on all 32 meetings |
| Open questions vs commitments | COMPLETE LOCALLY | P/R 1.0 on dev and held-out |
| Every decision, action and question keeps its source line (verbatim, speaker, time) | COMPLETE LOCALLY | extractor tests; browser test shows the evidence |
| Failed transcription creates no utterance or summary | COMPLETE LOCALLY | pipeline tests (`analysed=false`) |
| Searchable meeting history by keyword, person and date | COMPLETE LOCALLY | `test_meeting_history_search_by_keyword_person_and_date` |
| Source-linked answers through Ask Sunday ("previous meeting", "overdue tasks", "needs attention") | COMPLETE LOCALLY | `test_sunday_ai_regression`, `test_sunday_meetings_pipeline` |
| Real meetings | NOT TESTED | protocol and thresholds in WOVENWHALE_REAL_WORLD_VALIDATION.md |

## 2. Synthetic meeting evaluation

`fixtures/wovenwhale_meetings_eval.json` (24 meetings, used while fixing) and `fixtures/wovenwhale_meetings_holdout.json` (8
meetings, not used while fixing). English plus Hindi and Telugu code-mixing. Hard negatives: tentative proposals, "let's
think about it", questions phrased like tasks, a decision reversed in the same meeting, deadlines without owners, owners
without deadlines, unattributed speakers. Test: `test_sunday_meetings_eval.py`.

| Category | Dev before fixes P / R | Dev after P / R | Held-out P / R |
|---|---|---|---|
| Decisions | 0.611 / 0.733 | 1.000 / 0.933 | 1.000 / 0.625 |
| Action items | 0.795 / 0.745 | 1.000 / 1.000 | 1.000 / 0.714 |
| Owners | 0.969 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| Deadlines | 1.000 / 0.933 | 1.000 / 1.000 | 1.000 / 0.889 |
| Open questions | 0.800 / 0.800 | 1.000 / 1.000 | 1.000 / 1.000 |

Before the fixes the dev set had 5 invented owners and 3 reversed decisions kept; after, 0 and 0 on both sets.
**The held-out column is the realistic estimate.** The extractor misses phrasings it was not written for ("the plan is
settled", "I agree", bare imperatives, "bhej do", "forget that, we're switching to …"). Missing a decision is the safe
failure: nothing is invented, but the owner must check the transcript.

## 3. Defects fixed in this mission

Two-digit dates ("by 20 November") were missed; status statements and percentages ("went up by 8 percent") became tasks;
questions with a deadline became tasks; vocative questions ("Rohit, will the batch arrive…?") invented owners; "let me
know", "I'm going to be travelling" and "we'll …" invented owners; requirements, hedges and past references became
decisions; reversed decisions were kept; Hindi/Telugu code-mixed meetings extracted nothing; a truncated WAV gave HTTP 500;
meeting history could not be searched by person or date; "Which tasks are overdue?" and "What did we decide in the
previous meeting?" could get no answer or an answer from an older meeting. Found by the independent QA pass: a decision
reversed after a first analysis stayed in business memory as a fact; memories that a re-analysis of the same meeting no
longer produces are now marked outdated with an audit event (`test_reversed_meeting_decision_is_not_kept_as_a_fact_in_memory`).

## 4. Invariants

| Invariant | Status |
|---|---|
| Never invent speaker identities | COMPLETE LOCALLY |
| Never invent owners or deadlines (0 on 32 meetings) | COMPLETE LOCALLY (synthetic) |
| Proposals are not decisions; questions are not commitments | COMPLETE LOCALLY, with the recall limits above |
| Every decision and action keeps source evidence | COMPLETE LOCALLY |
| Failed transcription creates no fabricated summary | COMPLETE LOCALLY |

## 5. Known limitations

1. Uploaded audio has no speaker names unless Sarvam diarisation (key required) or typed lines are used.
2. A withdrawn (reversed) decision is excluded from stored outputs but not stored as its own record (that would need a
   migration).
3. `scripts/validate_recordings.py` measures the Kirana counter flow only; meeting scoring for real recordings uses the
   protocol in WOVENWHALE_REAL_WORLD_VALIDATION.md.
4. Recall on unseen phrasing (section 2).
