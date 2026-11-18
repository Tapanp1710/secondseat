# Error and failure report (Kirana and WovenWhale)

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **Status: these tests have NOT been performed.** This is a blank template. Results must not be claimed until the
> tests are performed.

Fill in one form for **each** thing that went wrong, as soon as possible after it happens. Use codes, never names.
Keep filled forms with the consent paperwork, **not in git** (see [DATA_HANDLING.md](DATA_HANDLING.md)).

```
Report no. ______        Date ________   Time (clock) ________   Filled in by (role) ______________

Business:   [ ] Kirana (counter)    [ ] WovenWhale (meeting)
Session / meeting code: ________   Conversation or meeting start time: ________
Scenario (e.g. K-09, W-04, or "natural"): ________
Language(s): [ ] Telugu [ ] Hindi [ ] English [ ] Code-mixed: ________
Conditions: distance ____ m   noise: [ ] quiet [ ] normal [ ] loud [ ] road   device: ______________
Capture: [ ] live   [ ] upload        Speech provider shown on screen: ______________

1. WHAT HAPPENED (what you saw on the screen or in the shop, in plain words)
____________________________________________________________________________
____________________________________________________________________________

2. WHAT SHOULD HAVE HAPPENED (from the scenario sheet or from what was really said/agreed)
____________________________________________________________________________

3. TRANSCRIPT EXCERPT  (only if every person quoted agreed to excerpts being kept:
                        consent log / form tick box checked?  [ ] yes  -> copy below   [ ] no -> describe in words)
   What Kaira wrote (copy exactly, with the speaker label and time shown):
   ______________________________________________________________________
   What was really said (observer's note):
   ______________________________________________________________________

4. TYPE (tick all that apply)
   Kirana:   [ ] wrong product  [ ] wrong quantity  [ ] wrong price  [ ] missed agreement
             [ ] extra agreed sale (no sale happened)   [ ] "Not agreed" shown as agreed
             [ ] price revision not shown as "needs clarification" / duplicate card
             [ ] old confirmation accepted new price  [ ] stock/revenue changed without confirm
             [ ] stock/revenue changed twice  [ ] customer labelled shopkeeper
             [ ] shopkeeper labelled customer  [ ] Kaira spoke / interrupted
   Meetings: [ ] invented decision  [ ] missed decision  [ ] wrong decision status
             [ ] invented owner  [ ] invented deadline  [ ] wrong owner / deadline
             [ ] invented speaker name  [ ] wrong speaker  [ ] missing or wrong evidence line
             [ ] withdrawn decision kept as decision  [ ] proposal or question shown as decision
   Both:     [ ] transcript missing / words lost  [ ] transcription wrong  [ ] app error message
             [ ] slow (seconds: ____ )  [ ] other business's data visible  [ ] other: __________

5. SEVERITY
   [ ] Critical  - a stop condition (see below). Stop the session.
   [ ] High      - wrong product/quantity/price/owner/deadline on a card or item that a careful
                   user would probably catch, or a missed agreement/decision.
   [ ] Medium    - wrong or missing transcript words, wrong speaker on a non-deciding line,
                   confusing wording, slow but usable.
   [ ] Low       - cosmetic.

6. WHAT WAS DONE (card rejected / edited / session stopped / re-enrolled ...)
____________________________________________________________________________

7. Screenshots taken? [ ] yes (file names, stored outside git): ______________   [ ] no

Reviewed by (second person, role) ________   Agrees with severity? [ ] yes [ ] no -> ______
```

Critical (stop conditions, from KIRANA_REAL_WORLD_VALIDATION.md §4a, WOVENWHALE_REAL_WORLD_VALIDATION.md and
VALIDATION_READINESS_CHECKLIST.md §E): a customer labelled shopkeeper; an extra agreed sale; stock or revenue changed
without a confirmation or twice; an old confirmation completing a revised price; another business's data visible;
Kaira speaking to a customer; an invented owner, deadline, decision or speaker identity; a transcript shown as live
when it came from a recording or the development adapter.
