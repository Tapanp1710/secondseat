# WovenWhale: participant consent form (template)

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **Status: these tests have NOT been performed.** No meeting participant has been recorded. Results must not be
> claimed until the tests are performed.

Print one copy per participant. Fill in the bracketed parts before printing. Keep signed forms on paper with the owner,
**never in git** (see [DATA_HANDLING.md](DATA_HANDLING.md)). This is a practical template, not legal advice; have it
checked if the meetings involve employees, clients or a jurisdiction with specific rules.

If a participant prefers Hindi or Telugu, translate this form and have the translation reviewed by a native speaker
before use; the translated form must say the same things.

---

**Consent to take part in a test of a meeting-notes app ("Kaira")**

Organiser: [owner name, role]                       Contact: [phone / email]
Meeting(s): [title or description, dates]            Participant code: P__ (the organiser fills this in)

**What the test is.** We are testing whether an app can write accurate notes of a business meeting: who said what,
the decisions taken, the tasks agreed, their owners and deadlines.

**What happens during the meeting.**
- The app listens through a laptop or phone microphone (live), or a recording of the meeting is uploaded to it.
- The audio is sent to a speech-to-text service (Sarvam) to be turned into text.
- The app never speaks during the meeting.

**What is stored.**
- **Not stored by the app: the sound recording.** The app processes the audio and discards it.
  If the organiser also makes a separate recording to check accuracy, it is kept on one computer, outside any shared
  folder, and deleted on [date] at the latest: [ ] a separate recording will be made   [ ] no separate recording.
- **Stored: the written transcript** (the words, a speaker label, the time of each line) and the notes made from it
  (summary, decisions, tasks, open questions), in the app's database for the test.
- Speaker labels are "Unknown speaker" or "Speaker 1, 2 …". The app does not identify people by voice and does not
  add names unless someone types them.
- Kept for: [N days / until the end of the test on (date)], then deleted.
- Who sees it: the organiser and the two reviewers who check the notes against what was said: [roles].
- Results that are published contain only counts and percentages, never your name or your words, unless you tick the
  box below.

**Your choices.**
- Taking part is voluntary. Saying no has no consequence for you.
- **You can ask to stop the recording at any time during the meeting**, without giving a reason. The organiser stops
  capture at once.
- You can withdraw afterwards by telling the organiser. Your lines will then be removed from the test data and not used
  in the scoring. (Removal is done by the database administrator; the organiser will confirm the date it was done.)

Please tick:
- [ ] I agree to the meeting being transcribed by the app as described above.
- [ ] I agree to the audio being sent to the speech-to-text service (Sarvam) for transcription.
- [ ] I agree to a separate recording for checking accuracy (only if one will be made).
- [ ] I agree that short quotes of what I said may be kept in error reports for the test team (not published).
- [ ] I agree that short quotes of what I said may appear in published results without my name. (Optional.)

Name ______________________   Signature ______________________   Date __________

Organiser ______________________   Signature ______________________   Date __________

---

## Organiser's checklist for consent

- [ ] Every person who will speak in the meeting has a signed form **before** capture starts. Late joiners sign before
      speaking, or capture is paused.
- [ ] The "Create meeting" box "Everyone in this meeting agrees to it being transcribed" is ticked only after that.
- [ ] Remote participants (phone/video): they received the form beforehand and replied in writing.
- [ ] Anyone who does not agree: hold the meeting without capture, or do not invite them to the test meeting.
- [ ] A participant asks to stop: stop capture (Stop / End meeting) at once; note the time on the meeting log; the
      rest of that meeting is not scored.
- [ ] Withdrawal after the meeting: note the date, ask the database administrator to remove that participant's lines,
      exclude the meeting (or those lines) from scoring.
