# Meeting dialogue-act proposer (rounds 5-6)

## Round 6: weights out of git, encoder choice, measured contribution

**Decision: the proposer stays OFF by default** (`SUNDAY_MEETING_ACTS=off`). On first-sight dev13 it raises decision
recall but lowers decision precision, with every encoder; the acceptance bar (decision P >= 0.90 with a recall gain) is not
met by any configuration. `SUNDAY_EMBED_MODEL` stays `small`: e5-base is no better on first-sight data and costs about
twice the time and 150 MB more memory.

**No weights in git.** `meeting_acts.npz` was removed from the repository (history keeps it). The committed, deterministic
script `secondseat/sunday/models/train_meeting_classifier.py` (run by `python scripts/build_kaira_models.py`) writes
`meeting_acts.<encoder>.npz` + a manifest into the git-ignored store (`apps/api/.kaira-models/` or `SUNDAY_MODEL_DIR`;
`secondseat/sunday/models/store.py`). The manifest records the training files with their sha256, the encoder repo /
revision / file, the script version (`meeting-acts/2`), hyper-parameters, thresholds and training metrics; the runtime
accepts the artifact only if all of it matches, else rules only (logged once). Training data (development only): eval,
dev2-dev12 (dev10 is development since round 5; dev12 is the round-6 independent set), blind3; 2,802 instances. dev13
is never read by the trainer (asserted), holdout / blind / blind4 / blind5 never.

**Comparison** (all heads trained in memory with the committed script's code and the round-5 hyper-parameters and
thresholds; nothing tuned on dev13). Development data, synthetic. Full extractor scored by
`tests/test_sunday_meetings_eval.totals` (strict); 95% intervals = meeting-level percentile bootstrap (5000, seed 5).
Rules baselines are c9ced38's (the other round-6 agents change the meeting rules, so absolute numbers will move after the
merge; read the deltas).

dev13 (30 meetings, independent author), scored ONCE per configuration at first sight:

| configuration | decisions P (tp/(tp+fp)) [95%] | decisions R (tp/gold) [95%] | actions P / R | withdrawn kept | false active | invented due |
|---|---|---|---|---|---|---|
| rules only (c9ced38) | 0.733 (22/30) [0.58, 0.89] | 0.265 (22/83) [0.17, 0.36] | 0.885 (54/61) / 0.692 (54/78) | 1 | 8 | 6 |
| rules + n-gram head | 0.708 (34/48) [0.59, 0.83] | 0.410 (34/83) [0.29, 0.53] | same as rules | 2 | 14 | 6 |
| rules + n-grams + e5-small | 0.679 (38/56) [0.59, 0.77] | 0.458 (38/83) [0.35, 0.57] | same | 1 | 17 | 6 |
| rules + n-grams + e5-base | 0.696 (39/56) [0.58, 0.80] | 0.470 (39/83) [0.36, 0.58] | same | 1 | 17 | 6 |

Deltas vs rules: decision precision -0.025 (n-grams), -0.054 (small), -0.037 (base); recall +0.145 / +0.193 / +0.205.
Owners, deadlines, conditional and open-question scores are unchanged or within one item (owners 51/0/1, deadlines
25/5/5, conditional 8/0/2 in every configuration). The action proposer adds nothing on dev13 (it only adds a task with a
rule-found owner).

Leave-one-author-file-out over the 13 training files (rules in-sample: they were developed on these files):

| configuration | decisions P [95% Wilson] | decisions R [95%] | actions P / R | withdrawn kept |
|---|---|---|---|---|
| rules only | 0.912 (301/330) [0.88, 0.94] | 0.669 (301/450) [0.62, 0.71] | 0.950 (452/476) / 0.893 (452/506) | 12 |
| rules + n-gram head | 0.876 (319/364) [0.84, 0.91] | 0.709 (319/450) [0.67, 0.75] | same | 13 |
| rules + n-grams + e5-small | 0.839 (322/384) [0.80, 0.87] | 0.716 (322/450) [0.67, 0.76] | same | 13 |
| rules + n-grams + e5-base | 0.849 (331/390) [0.81, 0.88] | 0.736 (331/450) [0.69, 0.77] | 0.952 (452/475) / 0.893 | 16 |

Reading: every head trades precision for recall, in both evaluations; the encoder heads trade more than the n-gram head;
e5-base is within noise of e5-small on precision and slightly higher on recall, at about twice the cost. None comes near
P >= 0.90 on first-sight data, so the proposer stays an opt-in research path.

Resources (development machine: i5-1135G7, 4 cores / 8 threads, Windows 11, Python 3.11, onnxruntime 1.32, encoder
intra-op threads 2 = `SUNDAY_EMBED_THREADS` default; other agents' jobs were running, so absolute times are noisy). One fresh
process per configuration; 20 runs; encoder cache cleared before every timed call (cold); `scripts/compare_kaira_models.py
resources`. Peak working set measured with GetProcessMemoryInfo (separate 3-run pass; the process also holds the DB driver).

| | rules only (`SUNDAY_EMBED=off`) | e5-small | e5-base |
|---|---|---|---|
| files on disk | 0 | 118 MB onnx + 17 MB tokenizer | 279 MB onnx + 17 MB tokenizer |
| load (encoder session + both heads) | 0 s | 2.4 / 3.0 / 3.1 s (3 processes) | 2.1 / 3.4 s |
| peak working set after load / end of workload | 35 / 79 MB | 466 / 498 MB | 619 / 651 MB |
| embedding, per sentence, median / p95 (n = 1200) | - | 11.3 / 18.7 ms (rerun 12.0 / 25.6) | 25.3 / 45.0 ms |
| Ask classification, per question, median / p95 (n = 1200) | 1.2 / 6.1 ms | 13.6 / 32.2 ms (rerun 11.8 / 29.6) | 29.1 / 94.2 ms |
| meeting analysis with the proposer on, per meeting (18.3 utterances), median / p95 (n = 200) | 13.3 / 21.9 ms | 66.7 / 102.1 ms (rerun 71.1 / 111.3) | 139.2 / 219.8 ms |
| determinism | identical verdicts and outputs in all 20 runs | identical in all runs; vectors of 60 sentences hash-identical across two processes (3ae676ef) | identical in all runs (6c285ae4) |
| failure behaviour | - | encoder or artifact missing / corrupt / mismatched -> rules only, logged once (tests in `test_sunday_r6_models.py`) | same; a base setting with only small artifacts built -> rules only |

Builds are deterministic: `python scripts/build_kaira_models.py` run twice into different folders gave byte-identical
`ask_intent.e5-small.npz` and `meeting_acts.e5-small.npz` (sha256 99253293... and 6a826249...).

## Round 5 (history)

Status: implemented and synthetically validated on development data only. No held-out claim is made here; the round-5
targets (decision P >= 0.90 / R >= 0.80, action P/R >= 0.90 on an unseen set) are **not met** on the validation set (dev10).

**Switched off by default** (`SUNDAY_MEETING_ACTS=on` enables it when the encoder and weights are present). Reason: in
model mode two held-out aggregate floors that pass with the rules fail - `test_sunday_meetings_eval.py`
`test_precision_recall[decisions-holdout]` (decision precision 0.889 < 0.95: one extra false positive) and
`test_sunday_r4_blind4_eval.py` (open-question precision 0.80 < 0.83). Those sets were only run, never inspected, and
nothing was tuned on them afterwards; with the improvement on dev10 / dev11 and a regression on two held-out sets, the
evidence does not justify turning it on by default. Default behaviour is therefore the rules (made faster, see below).

## What it is

`secondseat/sunday/meeting_classifier.py` scores each candidate sentence of a meeting with a 7-class softmax head:
`decision` (a decision / commitment of the group, or the agreement that takes it), `conditional`, `proposal`,
`withdrawal` (withdrawals and revisions; too few examples to learn apart), `action`, `question`, `other` (statements,
reported speech, hopes, jokes, hypotheticals, logistics). Features: hashed character 2-5-grams and word uni/bigrams
(crc32, 8192 buckets) plus the standardised 384-d embedding of the local encoder (`encoder.py`, multilingual-e5-small int8).
A second, n-gram-only head is the cheap prefilter of a cascade. Weights: in round 5 `secondseat/sunday/models/meeting_acts.npz`
(about 440 KB; since round 6 a locally built artifact, see above), produced by
`secondseat/sunday/models/train_meeting_classifier.py` (deterministic: fixed file list, fixed label rules,
zero-initialised full-batch Adam, 400 steps, seed recorded).

The classifier **proposes**; `meeting_extract.py` **validates** (`_model_acts`, `_promotion_block`, `_model_actions`):

| classifier says | what can happen (model mode only) | deterministic checks |
|---|---|---|
| decision >= 0.5 on a sentence the rules left as a statement / directive | it enters the existing decision state machine as a decision act (ratification, revision, withdrawal, supersession links apply as to a rule-found one) | identified speaker; no condition word; not reported speech / hope / joke / hedge / deferral / meeting logistics / negated or past decision; not a change / correction / revision cue (those stay with the rules' change handlers); one decision act per utterance; if it settles a proposal, the proposer must be another identified speaker, else `unresolved_candidates` (`agreement_needs_another_speaker`); right after a decision on the same subject it becomes that decision's evidence |
| conditional >= 0.5 (and above decision), or >= 0.15 with a condition word | the sentence is kept out of the decisions by every path (stated, agreed, uncontested) and listed as unresolved (`conditional`) | conditional storage / lifecycle is owned by the conditional-decision work (branch r5/cond5) |
| decision < 0.1 on a rule decision act | held back as unresolved (`rule_decision_doubted`) | |
| decision 0.3-0.5 | listed under `unresolved_candidates` (`low_confidence`) with the evidence line and scores | never a decision |
| action >= 0.5 (and above decision) on a sentence the rules did not make a task | an action item | only with an owner: a name the sentence addresses, or the identified speaker of a first person singular commitment; deadline only from the date parser and only with a deadline word; ownerless tasks stay with the rules |

Questions, reported speech, injected text, bare acknowledgements and withdrawals are never sent to the classifier.
Proposals keep their rule lifecycle (they are never promoted). Output in model mode adds `unresolved_candidates`
(`text, utterance_id, speaker, reason, scores, status: "unresolved"`) and `proposer: "meeting-acts:v1"`; these are not
persisted (the `sd.meeting_outputs.kind` check constraint has no such kind; a migration would be needed).

Rules-only mode (the default; or `SUNDAY_EMBED=off`, encoder or weights missing, or any classifier error): `meeting_classifier.available()`
is False and the output is byte-for-byte what the rules give (verified on every development fixture and the synthetic
workloads), without the two extra keys.

Determinism: features are fixed hashes and a fixed matrix product; each sentence is embedded on its own. `encoder.embed`
used to run up to 32 texts per ONNX call, and the int8 model quantises activations dynamically over the whole input, so a
text's vector changed with its batch-mates (up to 0.02 per component, also at equal token length) and the cache kept
whichever variant came first. `embed` now runs one text per call (regression test
`test_encoder_vectors_do_not_depend_on_the_batch`).

## Training data and labels

Training (development only): `wovenwhale_meetings_eval.json`, `_dev2` .. `_dev9`, `_blind3`, `_dev11`. Model selection:
`_dev10` (independent informal author), aggregate only until the option was chosen. Never used: `_holdout`, `_blind`,
`_blind4`, blind5. 1,920 training instances; label rules are in the training script's docstring (decisions and reversed
decisions = decision acts; decision_alt lines before the labelled decision = proposals, after = agreements (decision);
`truth.conditional` and hard negatives described as conditional = conditional; lifecycle / "withdrawn at uN" lines =
withdrawal; actions; any other line ending in "?" = question; the rest = other; optional labels left out). Instances:
single-sentence utterances as they are, labelled multi-sentence utterances as a whole, every sentence of unlabelled ones.

## Option evaluation (same split for all)

Group-wise splits: leave-one-file-out over the 11 training files (each file is one author; meetings never straddle a
split), and dev10 with the model trained on all 11. Utterance-level rows (b-d) score the classifier alone (a predicted
decision utterance matches the labelled one or its decision_alt line); (a) and (e) are the full extractor scored by
`tests/test_sunday_meetings_eval.py`. The rules were developed on the 11 training files, so their numbers there are
in-sample; dev10 and dev11 are first sight for the rules.

| option | split | decisions P / R | actions P / R | notes |
|---|---|---|---|---|
| (a) rules | 11 dev files (in-sample) | 0.933 / 0.835 (278/298, 278/333) | 0.977 / 0.969 (374/383, 374/386) | dev11 first sight 0.633 / 0.574 (31/49, 31/54) |
| (a) rules | dev10 | 0.478 / 0.216 (11/23, 11/51) | 0.952 / 0.678 (40/42, 40/59) | withdrawn kept 4 |
| (b) n-grams, t=0.5 | LOFO | 0.774 / 0.526 (175/226, 175/333) | 0.982 / 0.847 (327/333, 327/386) | |
| (b) n-grams, t=0.5 | dev10 | 0.600 / 0.353 (18/30, 18/51) | 0.977 / 0.712 (42/43, 42/59) | |
| (c) embeddings, t=0.5 | LOFO | 0.699 / 0.502 (167/239, 167/333) | 0.932 / 0.813 (314/337, 314/386) | L2 3e-4 |
| (c) embeddings, t=0.5 | dev10 | 0.889 / 0.314 (16/18, 16/51) | 0.929 / 0.661 (39/42, 39/59) | |
| (d) both, t=0.5 | LOFO | 0.710 / 0.634 (211/297, 211/333) | 0.966 / 0.896 (346/358, 346/386) | t=0.6: 0.751 / 0.526 |
| (d) both, t=0.5 | dev10 | 0.808 / 0.412 (21/26, 21/51) | 0.979 / 0.780 (46/47, 46/59) | t=0.6: 0.944 / 0.333 (17/18) |
| (e) rules + (c), gated | dev10 | 0.654 / 0.333 (17/26, 17/51) | 0.957 / 0.746 (44/46, 44/59) | withdrawn kept 4 |
| (e) rules + (d), gated (chosen) | LOFO (11 files) | 0.877 / 0.853 (284/324, 284/333) | 0.969 / 0.972 (375/387, 375/386) | withdrawn kept 6, invented deadlines 2 (dev11, as rules) |
| (e) rules + (d), gated (chosen) | dev11 fold | 0.629 / 0.722 (39/62, 39/54) | 0.860 / 0.845 (49/57, 49/58) | |
| (e) rules + (d), committed weights, final validators | dev10 | 0.594 / 0.373 (19/32, 19/51) | 0.952 / 0.678 (40/42, 40/59) | withdrawn kept 5 (rules 4), invented 0/0 |
| (e) rules + (d), committed weights, final validators | dev11 (training data) | 0.738 / 0.833 (45/61, 45/54) | 0.860 / 0.845 (49/57, 49/58) | withdrawn kept 8 (rules 7), invented deadlines 2 (rules 2) |

Latency, memory, determinism, failure: (a) see the performance table; (b) about 0.1 ms per sentence, 230 KB of weights;
(c)/(d) add one encoder call per embedded sentence (about 7-8 ms on an idle machine, 25-30 ms under load; the cascade
embeds rule decisions, proposals with a condition word and statements the n-gram head scores >= 0.3, at most 128 per
meeting), about 450 MB RSS for the encoder and 2.5 s to load it once; all deterministic (one text per encoder call);
any failure (missing package, files, weights, SUNDAY_EMBED=off, exception) falls back to the rules exactly.

Choice: (e) with (d). The classifier alone (d) is more precise than the rules on dev10, but without the lifecycle it
cannot tell a decision that is later withdrawn from a current one, and it gives no owners or links; inside the pipeline it
raises dev10 decision recall from 0.216 to 0.373 and precision from 0.478 to 0.594, with no invented owners or deadlines
there. Ownerless model tasks raised dev10 action recall to 0.780 but lowered owner recall on matched actions (an action
found without its owner counts as a missed owner), which broke the blind4 owners floor (1.0, run in aggregate only);
so the action proposer now adds a task only with a rule-found owner, and on dev10 it adds none (actions = rules). It does not reach the targets; the remaining decision errors on dev10 are mostly
rules-side (lower-case informal text defeats sentence splitting, so embedded questions are not seen as questions; missed
withdrawals and revisions; conditional Telugu / Hindi forms the small conditional class (12 examples) does not learn).

## Performance (Goal B)

Machine: 11th Gen Intel i5-1135G7 @ 2.40 GHz, 4 cores / 8 threads, Windows 11, Python 3.11; encoder intra-op threads 2
(`SUNDAY_EMBED_THREADS`). Other agents' jobs were running (CPU load 36-94%), so absolute numbers are noisy; the A/B rows
interleave base and new runs in one process to compare under the same load. Workloads: 50 / 200 / 1000 utterances drawn
from varied development meetings (11 files, shuffled with a fixed seed), and the repetitive 1000-utterance input of
`test_performance_1000_utterances`. Every run is cold (all lru caches and the encoder cache cleared). 20 runs each.

| workload | rules-only before (de898ca) median / p95 | rules-only after median / p95 | model mode median / p95 |
|---|---|---|---|
| mix 50 | 35.5 / 44.8 ms | 34.3 / 43.6 ms | 246 / 289 ms |
| mix 200 | 171.5 / 198.4 ms | 146.5 / 200.4 ms | 841 / 1025 ms |
| mix 1000 | 1250 / 1433 ms | 864 / 936 ms | 2155 / 2342 ms |
| repetitive 1000 (existing test) | 890 / 995 ms | 220 / 256 ms | 250 / 322 ms |

On a quieter machine earlier (5 runs): mix 1000 1533 -> 407 ms, repetitive 1000 1047 -> 165 ms. The 1.0 s violations of
`test_performance_1000_utterances` came from quadratic work, now removed with identical output on every development
fixture and workload (rules-only): action de-duplication scanned all earlier actions and re-normalised their text per
sentence; decision de-duplication likewise; `_link_support` scanned the meeting from its start for every accepted
decision; `ante` copied the meeting prefix per call; `settle_uncontested` scanned all sentences per proposal; open-question
linking looped over all decisions per question; the summary loop re-ran a max over all sentences for every near-duplicate
it skipped (quadratic on repetitive meetings). Also: per-sentence memoisation of stage-1 acts and of action detection
(repeated lines), `_key` / `_addressee` caches, precompiled long patterns. Remaining cost is linear regex work per sentence.

Model mode embeds at most 128 sentences per meeting (cascade above), so its extra cost is bounded (about 1-2 s at most under
load, 7-8 ms per sentence idle). Batching was measured and rejected: it changes the vectors (dynamic int8 quantisation),
which breaks same-input-same-output. Memory (working set): rules-only 28 MB after import, 33 MB after a 1000-utterance
meeting; model mode 448 MB after loading the encoder and weights, 482 MB after a 1000-utterance meeting (peak 551 MB).
Regression tests: `test_rules_only_latency_budget` (50 / 200 / 1000: 0.4 / 0.8 / 2.0 s ceilings), `test_rules_only_repetitive_meeting_is_not_quadratic`
(0.5 s; 0.89-1.05 s before), `test_model_mode_latency_budget` (2 / 4 / 6 s, skipped without the encoder).
