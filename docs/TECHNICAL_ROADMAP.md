# Technical roadmap (evidence-driven)

Ordered by how much they would improve trustworthiness. Each entry states the evidence that should decide it.

1. **Let outcomes arrive (blocks the core loop).** Production data is a static snapshot, so live forecasts can never be scored and alerts never change. Two options:
   - connect a real order, inventory and purchase-order feed;
   - add an owner-triggered "advance simulation day" that generates the next day of synthetic data and moves `sim_as_of`.

   Either way, `evaluate_due` then scores matured live forecasts, as already implemented and tested. *Done when:* the production scorecard shows live, not just replay, evaluations.

   *Interim (done, isolated):* `scripts/simulate_business_week.py` advances the date on a **local or CI** database
   inside one transaction that is always rolled back. It refuses non-local hosts and has no commit option.
   With it, live scoring, alert clearing, cooldown suppression and the 24 h escalation flag are exercised and
   regression-tested (`test_sim_clock_harness.py`). This proves the mechanics, not production behaviour.
2. **Demand: clean the history, not the model.** The model loses mainly on (a) promotion spikes carried forward and (b) stock-capped days treated as true demand. Exclude promotion days and stock-out days from the averaging window, then re-run the walk-forward study. *Adopt only if* it beats `demand-hist-avg-1.2` on the development half and is not worse on new test cutoffs.
3. **Demand blend re-test.** `0.25·model + 0.75·average` led on the test half. Re-test it on the next 10 cutoffs only, with no tuning.
4. **Revenue intervals.** ACI still under-covers (64–71%).
   - Re-evaluate once there are more than about 6 months of history.
   - Consider modelling growth explicitly; every method under-forecast Sept–Nov.
5. **Decision parser evaluation set.** Collect real proposals with their expected category, premises and quantities, and measure the rule-based parser against them before considering an LLM parser. An LLM parser must keep figures from tools only.
6. **Free-tier reliability.** Cold starts and sleep are inherent to free hosting. An external free uptime pinger would keep it awake, but it may breach provider terms. Not done.
7. **Voice.** Follow `docs/VOICE_DEVICE_TEST.md` on a real device in Chrome or Edge, and record the result there. Until then voice stays "tested with scripted speech events".
8. **Multi-tenancy.** Only when a second organisation needs the same deployment.

COST_BLOCKED by policy: paid Render instance (no sleep), paid LLM or speech providers.
