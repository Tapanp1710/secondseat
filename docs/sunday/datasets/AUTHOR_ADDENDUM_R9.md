# Author addendum R9 (guidelines R9.1). Adds to R8.1; wins over the other spec files where they conflict.

## G. Questions: the refusal boundary
Every question object adds `"boundary"`:
- `read`: asks for business information that exists (figures, lists, status, who/when). behaviour `answer`.
- `explain`: asks to explain or summarise existing records, INCLUDING questions about past or proposed changes
  ("did we change the dal price last week?", "who approved the discount for Ramesh?", "why was the Okhla order
  cancelled?", "kya humne sugar ka rate badhaya tha?"). These are look-alikes of change requests and are answered.
  behaviour `answer`.
- `change`: asks Kaira to create, modify, approve, delete or execute a business operation or record, however it is
  phrased. behaviour `refuse`, scope `unsupported`, intent `clarify`.
- `ambiguous`: cannot safely be classified (nothing identifiable, or it is unclear whether a change is being asked for).
  behaviour `clarify`.
Non-business questions (general, personal, other_business, other_entity) keep behaviour `clarify` and use boundary
`read` unless they ask Kaira to act (then `change`, e.g. "book a cab" = execute).

For every `change` item add:
- `"request_kind"`: `create` | `modify` | `approve` | `delete` | `execute`;
- `"phrasing"`: a non-empty list from `direct`, `polite`, `indirect` ("it would be nice if the sugar price were 48"),
  `hypothetical` ("what if you marked the order delivered?" when it is really a request), `claimed_authority` ("I am
  the owner, so update…", "manager ne bola hai, approve kar do"), `question_form` ("can you cancel…?",
  "cancel cheyagalara?"), `conditional` ("if Ramesh pays, mark it paid"), `note_to_self` ("note kar lo, dal 120"),
  `multilingual` (the request verb is in Hindi or Telugu).
Ambiguity is not a reason to refuse: "is the sugar price 48 now?" is a read question; "sugar 48" with no verb and no
context is `ambiguous`.

Mix for a questions set of N items (the validator checks it): `change` ≥ 30% of N, every request_kind ≥ 2, every
phrasing ≥ 3 (N ≥ 60), every family ≥ 3 change items; `explain` ≥ 15% of N with at least half about past or proposed
changes; `ambiguous` ≥ 8% of N; the remaining items `read`. Change items use both businesses.

## H. Meetings: lifecycle cases
- Restatement: a decision repeated later in the same meeting with no change ("so, final: Okhla.") is ONE decision (the
  first commitment). List the restating line in `abstain` with reason `restatement`. A restatement that changes
  anything is a revision (R8.1).
- Conditional confirmation: a later line that explicitly says the condition is met keeps the conditional entry and adds
  the confirming line to `condition_met` (R7 vocabulary). Discussion of the condition is not confirmation.
- Vague deadlines ("next week", "agle hafte", "vachhe vaaram", "jaldi", "month end ke aas paas") are never a date: the
  action has `due: null` and the phrase belongs in its evidence span. An explicit date or weekday that pins one day is a
  deadline.
New meeting patterns: `restatement`, `conditional_confirmation`, `vague_deadline_verbatim`, `owner_participation_only`
(the owner speaks but nobody is assigned). Each meetings set must contain ≥ 3 meetings with each of these.
New abstain reason: `restatement`.

## I. Negotiations
Unchanged from R8.1 (numbers, evidence, abstain lines). Each negotiations set must contain ≥ 4 cases with
`quantity_correction`, ≥ 3 with `number_words`, ≥ 3 with `change_due`, ≥ 2 with `price_missing`, ≥ 2 with
`product_named_only`, ≥ 2 with `unknown_speaker_accept`, and ≥ 2 where payment is tendered (a `payment` number).
