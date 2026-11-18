# Data handling for acceptance tests

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **Status: these tests have NOT been performed.** No real participant has been recorded. Results must not be claimed
> until the tests are performed.

## 1. What Kaira stores and what it does not

| Item | Stored? | Where / how long |
|---|---|---|
| Raw audio from the counter or meeting microphone | **No.** Audio is processed in memory and discarded. There is no audio column in the database (security review §7, `test_no_audio_is_stored_anywhere`). | — |
| Audio sent for transcription | Sent to Sarvam (speech-to-text service) over HTTPS when Sarvam is the provider. Sarvam's own terms apply to what they keep. | Outside Kaira's control |
| Transcript text (the written words, with speaker label and time) | **Yes**, in the business's database. | Kept until the owner removes one conversation (section 3), or redacted after `SUNDAY_TRANSCRIPT_RETENTION_DAYS` days if that setting is configured (off by default) |
| Pending decisions, sales, stock changes, meeting decisions and action items | **Yes**. Decision cards and meeting items quote short pieces of the transcript as evidence. | Kept. Removing a conversation (section 3) removes every quote of it. Retention also replaces the decision cards' evidence quotes of the utterances it redacts; meeting items and memories keep their wording under retention |
| Usage counters (how many seconds of audio were transcribed) | Yes, durations only, no audio or text | Kept |
| Shopkeeper voice enrolment | A voice profile (numbers describing the voice), not the recording | Kept until re-enrolment or deletion of the business |

Before the first session, the owner decides the **retention period** for test transcripts (suggested: 30 days, or "deleted
when the test ends") and writes it into the consent texts where they say `[N days]`.

## 2. Rules during the test

1. Use a **separate test business** created for the acceptance test (for example "Acceptance test – Kirana – <date>"),
   never the demo business and never a business with real trading data you want to keep. This makes deletion simple.
2. Recordings made for scoring with `scripts/validate_recordings.py` (phone voice recorder, WAV files) are kept **outside
   the repository**, in a folder such as `C:\SundayAcceptance\<date>\`, on one laptop, not synced to a shared cloud folder.
3. **Never commit recordings, transcripts of real people, filled consent forms or filled result sheets that contain real
   transcript excerpts to git.** The repository may contain only blank templates and anonymised summary numbers.
   Before any commit, run `git status` and check that no `.wav`, `.m4a`, `.mp3`, `.json` manifest of real sessions or
   scanned form is listed.
4. Names: in all result sheets, use roles and codes ("Shopkeeper", "Customer C07", "Participant P3"), never names.
   The table that links codes to people stays on paper with the consent forms.
5. Transcript excerpts in error reports are allowed only when that participant consented to excerpts being kept
   (tick box on the consent log / form). Otherwise describe the problem in your own words.
6. Never paste the Sarvam key into a document, chat or file; follow SARVAM.md "Live verification procedure" step 4.

## 3. Deleting test data afterwards

| What | How | Who |
|---|---|---|
| Recordings and manifests on the laptop | Delete the folder, then empty the Recycle Bin. Note the date on the consent log. | Owner / technical helper |
| `results.json` / `results.md` from the harness | Keep the summary numbers (copied into the results template, without excerpts); delete the files if they contain transcript text of people who did not agree to excerpts being kept | Technical helper |
| Transcripts, decisions and sales in the test business | Per conversation: the owner's **remove** action (below) removes its words everywhere. The whole test business: there is no in-app delete; remove it with a database administrator (table owner) action on the deployment's database, or set `SUNDAY_TRANSCRIPT_RETENTION_DAYS` so transcript text (and decision evidence quotes) are redacted automatically. Record which option was used and when. | Owner / database administrator |
| A customer or participant who withdraws consent after speaking | Note the conversation or meeting and the time on the consent log at once. The **owner** then removes that conversation in the app (`POST /api/sunday/b/{biz}/conversations/{cid}/redact` with a reason, e.g. "consent withdrawn", and `confirm: true`). In one step it stops live capture and ends the conversation if it is still running, replaces every line with "[removed at the owner's request: consent withdrawn]", removes every copy of the words (decision evidence quotes, meeting decisions / actions / summary text, memories that came only from that conversation, notification and operation labels), and turns its open decisions into rejected ones ("consent withdrawn", no sale). Sales already confirmed, stock, revenue and amounts stay exactly as they were. An audit row records who, when, the reason and how many items were changed, never the removed words. It cannot be undone. Do not use the conversation in scoring. | Owner |
| Paper consent forms | Keep them as long as the transcripts exist, plus the period your legal advice requires; then shred | Owner |

Withdrawal of consent no longer depends on a database administrator: the owner removes the conversation in the app
(above). What it keeps: the speaker labels of the lines, meeting item owners and due dates, product, quantity and price
of decisions, and the conversation's title (typed by the owner, not heard). Outside Kaira's database, copies the owner
must still handle by hand: recordings and harness result files on the laptop (rows above) and anything Sarvam retains
(its own terms).

## 4. Before anything is published

Only aggregate numbers (counts, percentages, latency) and anonymised descriptions go into
`KIRANA_REAL_WORLD_VALIDATION.md` / `WOVENWHALE_REAL_WORLD_VALIDATION.md`. Check each row once more for names, phone
numbers, shop addresses and quoted speech before committing.
