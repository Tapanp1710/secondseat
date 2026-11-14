"""Conversation orchestration: user message → approved tools → grounded reply.

Two planners share the same tools and evidence trail:
  * LLM planner (xAI / Gemini) with function calling, bounded rounds and a strict
    grounding prompt;
  * deterministic planner used when no LLM is configured or the LLM call fails.
Text and voice requests go through exactly the same path.
"""
import json
import re

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..config import get_settings
from ..db import one, org_scope, rows
from ..errors import ApiError
from ..services import ops
from . import tools as T
from .providers import provider_available, provider_chain, record_failure, record_success

# Write-capable tools: replies that used them are never served from cache.
_WRITE_TOOLS = {"create_decision_review", "run_hypothetical_scenario", "simulate_demand_supply_shock"}
_CACHE: dict[tuple, tuple[float, dict]] = {}
CACHE_TTL_S = 600

SYSTEM = """You are SecondSeat, an AI colleague at {org} (a SIMULATED demo company; all data is synthetic).
Today in the business simulation is {as_of}.
Rules:
- Use the provided tools for every business fact. Never invent numbers, events, people or outcomes.
- Every figure you state must appear in a tool result. Name its source briefly (e.g. "PO-0412", "inventory snapshot {as_of}").
- If the tools do not contain the answer, say what is missing.
- Be direct and concise (≤ 170 words unless asked). Lead with the answer or recommendation, then evidence, then uncertainty.
- Management has final authority. Never claim to have executed an action; you can only analyse, record reviews and run hypothetical scenarios.
- Forecast accuracy figures are from synthetic historical replay, not real-world validation. Never invent a trust score.
- Hypothetical scenario results are not facts; label them as hypothetical.
- If the channel is voice, answer in plain spoken sentences without markdown or tables."""


def _conversation(conn: Connection, user: dict, conversation_id: str | None, channel: str) -> str:
    if conversation_id:
        c = one(conn, "select id, user_id from ss.conversations where id = cast(:i as uuid)", i=conversation_id)
        if not c or str(c["user_id"]) != user["id"]:
            raise ApiError(404, "not_found", "Conversation not found.")
        return str(c["id"])
    return str(one(conn, "insert into ss.conversations(user_id, channel) values (cast(:u as uuid), :c) returning id", u=user["id"], c=channel)["id"])


def _history(conn: Connection, cid: str, limit: int = 10) -> list[dict]:
    h = rows(conn, "select role, content from ss.messages where conversation_id = cast(:c as uuid) order by id desc limit :l", c=cid, l=limit)
    return [{"role": m["role"], "content": m["content"]} for m in reversed(h)]


# ───────────────────────── deterministic planner ─────────────────────────

class _Routed(list):
    """A plan (list of tool calls) that came from a business-question route: its reply labels every statement."""

    def __init__(self, calls, business: bool = False):
        super().__init__(calls)
        self.business = business


def _plan(msg: str, role: str = "analyst", conn: Connection | None = None, context: str = "") -> list[tuple[str, dict]]:
    """Deterministic routing. ``conn`` lets entity detection use this organisation's own catalogue and supplier
    names; ``context`` is the previous user message (for follow-ups such as "what alternatives were considered?")."""
    t = msg.lower()
    calls: list[tuple[str, dict]] = []
    if re.search(r"\b(e-?mails?|phone|mobile|contact details|home address|addresses)\b", t) and re.search(r"customer|client|buyer|shopper", t):
        return _Routed([("explain_data_limits", {"reason": "personal_data", "requested": "customer contact details"})], business=True)
    other = _other_org_named(conn, t)
    if other:
        return _Routed([("explain_data_limits", {"reason": "other_org", "requested": other})], business=True)
    outside = _outside_records(conn, t)
    if outside:
        return _Routed([("explain_data_limits", {"reason": "out_of_range", "requested": outside})], business=True)
    if re.search(r"\b(can we|should we|shall we|accept|take on|commit)\b", t) and re.search(r"\d", t) \
            and not re.search(r"(marketing|ad|advertising)\s+(spend|budget)|discount", t):
        if T.ROLE_RANK[role] >= T.ROLE_RANK["manager"]:
            return [("create_decision_review", {"proposal": msg})]
        calls.append(("get_inventory", {"product": msg}))
    biz = _business_plan(msg, role, conn, context)
    if biz is not None:
        return _Routed(calls + biz if calls else biz, business=True)
    named_product = _mentions_product(conn, msg)
    if re.search(r"what if|hypothetical|simulate|scenario", t):
        pct = re.search(r"(increase|rise|grow|jump|drop|fall|decrease|reduce)s?\w*\s+(?:by\s+)?(\d{1,3})\s*%|(\d{1,3})\s*%\s*(more|less|higher|lower)", t)
        late = re.search(r"(\d{1,2})\s*days?\s*late|late by\s*(\d{1,2})", t)
        product = re.search(r"set", t) or named_product
        if (pct or late) and product:
            change = 0.0
            if pct:
                n = float(pct.group(2) or pct.group(3))
                down = (pct.group(1) or "") in ("drop", "fall", "decrease", "reduce") or (pct.group(4) or "") in ("less", "lower")
                change = -n if down else n
            return [("simulate_demand_supply_shock", {"product": msg, "demand_change_pct": change,
                                                      "supplier_extra_delay_days": int((late.group(1) or late.group(2))) if late else 0})]
        calls.append(("get_risks", {}))
    if re.search(r"alert|warning|early warning|what should i (look|worry)|needs? attention", t):
        calls.append(("get_alerts", {}))
    if re.search(r"why did we|why we|previous (supplier|decision)|reject|decided to|decision to|what did we decide", t):
        q = re.sub(r"\b(why|did|we|what|the|a|an|our|previous|decide|decided|decision|to|reject|rejected|was|is)\b", " ", t)
        q = " ".join(w for w in re.sub(r"[^a-z0-9\s]", " ", q).split() if len(w) > 2)[:120]
        calls.append(("recall_decisions", {"query": q or "supplier"}))
    if re.search(r"predict|forecast|track record|accura|brier|baseline|ledger", t):
        dom = "supplier_delay" if "supplier" in t or "delay" in t else "stockout" if "stockout" in t or "stock out" in t else "demand" if "demand" in t else None
        calls.append(("get_forecasts", {"domain": dom} if dom else {}))
    if re.search(r"(why|cause|caused|root cause|explain).*(stock ?out|ran out|run out|inventory problem|shortage)|(stock ?out|shortage).*(why|cause)", t):
        # No product named → the tool explains this organisation's costliest recent stockout.
        calls.append(("explain_stockout_root_cause", {"product": msg} if named_product else {}))
    if re.search(r"commit|promis|unresolved|outstanding|overdue", t):
        calls.append(("get_commitments", {"status": "open"}))
    sup_name = _supplier_name(conn, msg)
    if re.search(r"supplier|vendor|deliver(y|ies) from|delay|late po|purchase order|lead time|weaves|textiles|mills", t) or sup_name:
        calls.append(("get_supplier_status", {"supplier": sup_name} if sup_name else {}))
    if re.search(r"stock|inventory|available|units left|reorder|sku", t):
        m = re.search(r"(?:of|for|about)\s+(?:the\s+)?([A-Za-z][A-Za-z\s-]{3,60}?)(?:\?|$|\s+(?:shirt|kurta|dress|saree)s?\b)", msg)
        calls.append(("get_inventory", {"product": msg} if named_product else {}))
    if re.search(r"why did|what happened|decid|decision|meeting|rationale|previous|last time|history|post-?mortem|promotion|campaign", t) or not calls:
        q = re.sub(r"\b(why|did|what|happened|after|the|we|management|our|is|was|a|an|of|to|in|on|for|and|previous|last|tell|me|about)\b", " ", t)
        q = re.sub(r"[^a-z0-9\s]", " ", q)
        q = " ".join(w for w in q.split() if len(w) > 2)[:120] or msg[:120]
        calls.append(("search_memory", {"query": " or ".join(q.split()[:6])}))
    if re.search(r"revenue|sales|orders|margin|aov|growth|how are we doing|business health|kpi", t):
        calls.append(("get_business_metrics", {"days": 30}))
    explaining = any(n == "explain_stockout_root_cause" for n, _ in calls)
    if re.search(r"risk|worr|attention|problem|exposure", t) and ("get_risks", {}) not in calls and not explaining:
        calls.append(("get_risks", {}))
    return calls[:4]


# ───────────────────────── business questions (0008 data) ─────────────────────────
# Every statement in these replies carries its basis. Figures are copied from tool results, never computed here.
FACT, INFER, FCAST, ASSUME = "Fact (records): ", "Inference: ", "Forecast (ledger): ", "Assumption: "
_GENERIC_PRODUCT_RE = r"shirt|kurta|dress|saree|trouser|top|dupatta|sku-"


def _mentions_product(conn: Connection | None, msg: str) -> bool:
    if re.search(_GENERIC_PRODUCT_RE, msg.lower()):
        return True
    if conn is None:
        return False
    from ..services.analysis import find_product
    try:
        return find_product(conn, msg) is not None
    except Exception:
        conn.rollback()
        return False


def _supplier_name(conn: Connection | None, msg: str) -> str | None:
    if conn is not None:
        from ..services.analysis import find_supplier
        try:
            s = find_supplier(conn, msg)
        except Exception:
            conn.rollback()
            s = None
        if s:
            return s["name"]
    # Fallback when no connection is available: a capitalised name with a common supplier suffix.
    m = re.search(r"\b([A-Z][a-z]+)\s+(Weaves|Textiles|Mills|Exports|Fabrics|Handlooms|Crafts|Looms|Industries|Garments)\b", msg)
    return m.group(0) if m else None


def _subject(conn: Connection | None, msg: str) -> str | None:
    """The entity a decision question is about: a supplier or product of this org, else the distinctive words."""
    name = _supplier_name(conn, msg)
    if name:
        return name
    if conn is not None:
        from ..services.analysis import find_product
        try:
            p = find_product(conn, msg)
        except Exception:
            conn.rollback()
            p = None
        if p:
            return p["name"]
    words = [w for w in re.findall(r"[a-z0-9][a-z0-9-]{2,}", msg.lower()) if w not in T._Q_STOP and w not in
             {"management", "alternatives", "options", "considered", "other", "were", "there", "else", "instead"}]
    return " ".join(words[:6]) or None


def _business_plan(msg: str, role: str, conn: Connection | None, context: str) -> list[tuple[str, dict]] | None:
    t = msg.lower()
    pct_m = re.search(r"(\d{1,3}(?:\.\d)?)\s*(?:%|percent|per\s*cent)", t)
    if re.search(r"(marketing|ad|ads|advertising|campaign)\s+(spend|spending|budget|expenditure|investment)", t) and pct_m:
        down = re.search(r"\b(cut|reduce|decrease|lower|drop|fall)", t)
        n = float(pct_m.group(1))
        return [("run_hypothetical_scenario", {"kind": "marketing_spend", "inputs": {"spend_change_pct": -n if down else n, "days": 28}}),
                ("get_marketing_performance", {})]
    if pct_m and re.search(r"discount|promotion|% off|sale\b", t) and re.search(r"impact|effect|happen|what if|cost|worth|financial", t):
        return [("run_hypothetical_scenario", {"kind": "promotion", "inputs": {"discount_pct": float(pct_m.group(1)), "days": 14}})]
    if re.search(r"(expected|forecast|projected|predicted|expect)\b.*\b(revenue|sales)|(revenue|sales)\b.*\b(next|coming)\s+(\w+\s+)?(weeks?|month|days)", t):
        return [("get_revenue_forecast", {}), ("get_financials", {"days": 30})]
    if re.search(r"why\b.*\b(revenue|sales)\b.*\b(declin|drop|fall|fell|down|decreas|lower)", t):
        return [("get_financials", {"days": 30, "include_drivers": True}), ("get_marketing_performance", {}),
                ("get_incidents", {"limit": 5}), ("get_courier_performance", {"days": 30})]
    if re.search(r"what is happening|what's happening|state of the business|how is the business|business (right now|overview|summary)", t):
        return [("get_financials", {"days": 30}), ("get_alerts", {}), ("get_support_summary", {"days": 30}),
                ("get_incidents", {"status": "open", "limit": 5})]
    if re.search(r"high sales but (poor|low|weak|thin)|(poor|low|weak|thin) margins?", t):
        return [("get_product_performance", {"sort": "revenue", "flag": "low_margin_high_sales"})]
    if re.search(r"(driv|generat|mak)\w* (the )?most profit|most profitable|top profit|highest profit", t) and "campaign" not in t:
        return [("get_product_performance", {"sort": "profit"})]
    if re.search(r"(likely|going|about|will|next|soon|face|facing|risk)\b.*\b(run out|stock ?out|out of stock)", t):
        named = _mentions_product(conn, msg) and not re.search(r"\bproducts\b|\bwhich\b", t)
        return [("get_inventory", {"product": msg} if named else {}), ("get_forecasts", {"domain": "stockout"})]
    if re.search(r"(previous|past|earlier|prior|historical)\b.*\bdecisions?\b.*\b(relevant|similar|apply|current|related|now)"
                 r"|decisions?\b.*\b(relevant|related) to\b|how should .{0,40}\blessons?\b|lessons?\b.*\b(next|current|affect|apply)", t):
        return [("get_relevant_precedents", {}), ("get_risks", {})]
    if re.search(r"(deliver|courier|late|shipping)\w*\b.*\b(churn|retention|repeat|lapse|leav|lose)", t):
        return [("get_courier_performance", {"days": 90}), ("get_support_summary", {"days": 60}), ("get_customer_retention", {})]
    if re.search(r"products?\b.*\b(contribution|margin)", t) and re.search(r"destroy|erod|low|poor|thin|hurt|negative|kill", t):
        return [("get_product_performance", {"sort": "revenue", "flag": "low_margin_high_sales"})]
    if re.search(r"campaigns?\b.*\b(profitable|valuable|best|highest[- ]value)\b.*\b(customers|buyers)", t):
        return [("get_marketing_performance", {"sort": "roas"})]
    if re.search(r"(caus|driv|why|reason|behind)\w*\b.*\bstock ?-?out (risk|exposure)|stock ?-?out (risk|exposure)\b.*\b(caus|why)", t):
        return [("get_risks", {}), ("get_inventory", {}), ("get_supplier_status", {})]
    if re.search(r"(customer|segment)s?\b.*\b(inactive|lapsing|lapsed|churn|dormant)|churn|retention|at risk of (leaving|churn)", t):
        return [("get_customer_retention", {})]
    if re.search(r"why did (management|we|they) (choose|chose|pick|select|go with|switch to|appoint|onboard)|why was .* (chosen|selected)", t):
        subj = _subject(conn, msg)
        return [("get_decision_history", {"query": subj} if subj else {}), ("search_discussions", {"query": subj} if subj else {})]
    if re.search(r"alternatives?\b.*\bconsidered|what (other )?options (were|did)", t):
        subj = _subject(conn, msg) if not re.fullmatch(r"\W*what alternatives (were|have been) considered\W*", t) else None
        if not subj and context:
            subj = _subject(conn, context)
        return [("get_decision_history", {"query": subj, "limit": 3} if subj else {"limit": 3})]
    if re.search(r"repeat\w*\b.*\b(mistake|error)", t):
        return [("get_decision_history", {"outcome_class": "failure"}), ("get_alerts", {}), ("get_risks", {})]
    if re.search(r"decisions?\b.*\b(fail|went wrong|did not work|didn't work|backfired|negative)|failed decisions?", t):
        return [("get_decision_history", _with_cat({"outcome_class": "failure", "limit": 6}, t))]
    if re.search(r"\b(learn|learned|learnt|lesson)", t):
        topic = "seasonal campaign" if "season" in t else (_subject(conn, msg) or "campaign")
        return [("get_decision_history", {"query": topic, "limit": 4}), ("get_marketing_performance", {})]
    if re.search(r"decisions?\b.*\b(attention|urgent|immediate|pending|overdue)", t):
        return [("get_decision_history", {"outcome_class": "pending", "limit": 6}), ("get_commitments", {"status": "open"}),
                ("get_alerts", {"min_severity": "high"})]
    if re.search(r"supplier\w*\b.*\b(likely|cause|causing|risk|problem)", t):
        return [("get_supplier_status", {}), ("get_forecasts", {"domain": "supplier_delay"})]
    if re.search(r"(support )?tickets?\b.*\b(increas|rising|rise|up|grow|spik)|why\b.*\btickets", t):
        return [("get_support_summary", {"days": 30}), ("get_courier_performance", {"days": 30}), ("get_incidents", {"limit": 5})]
    if re.search(r"courier|carrier|logistics partner|shipping partner|delivery partner", t):
        return [("get_courier_performance", {"days": 90})]
    if re.search(r"department\b.*\b(workload|backlog|unresolved|open)|unresolved workload|largest (backlog|workload)", t):
        return [("get_support_summary", {"days": 60}), ("get_commitments", {"status": "open"}), ("get_incidents", {"status": "open"})]
    if re.search(r"(affect|hurt|impact|threaten)\b.*\b(next week|revenue)|operational issues", t):
        return [("get_alerts", {}), ("get_inventory", {}), ("get_courier_performance", {"days": 30}),
                ("get_incidents", {"status": "open", "limit": 5}), ("get_revenue_forecast", {})]
    if re.search(r"(biggest|top|main|key|largest|five|5)\b.*\brisks?", t):
        return [("get_risks", {}), ("get_alerts", {"min_severity": "high"}), ("get_marketing_performance", {}),
                ("get_courier_performance", {"days": 30}), ("get_customer_retention", {})]
    if re.search(r"prioriti[sz]e|priorities|focus on this week|what should (management|we|i) (do|focus)", t):
        return [("get_alerts", {"min_severity": "high"}), ("get_decision_history", {"outcome_class": "pending", "limit": 4}),
                ("get_commitments", {"status": "open"}), ("get_financials", {"days": 30}), ("get_support_summary", {"days": 30})]
    if re.search(r"(reorder|re-order|restock)\b.*\b(best ?seller|best-selling|top seller)|switch(ing)? suppliers?", t):
        return [("get_bestseller_supply", {}), ("get_decision_history", {"query": "supplier", "limit": 3})]
    # ── broader routing (general intents; figures still come only from the tools) ──
    carrier = _carrier_name(conn, msg)
    if carrier or re.search(r"late deliver|delivery delays?|deliveries (are|were) late|delayed deliveries", t):
        calls = [("get_courier_performance", {"days": 90})]
        if re.search(r"refund|support|ticket|repeat|retention|customer", t):
            calls += [("get_support_summary", {"days": 60}), ("get_customer_retention", {})]
        if re.search(r"decid|decision|shift|move|recommend|switch", t):
            calls.append(("get_decision_history", {"query": carrier or "courier", "limit": 3}))
        return calls
    if re.search(r"(strongest|best|weakest|worst|highest|lowest)\b.*\b(revenue |sales )?weeks?\b", t):
        return [("get_financials", {"days": 90, "rank_weeks": True})]
    if re.search(r"first (and|vs\.?|versus) second half|second half|first half|(changed|change) (between|over) (the )?(two|first)", t):
        return [("get_financials", {"days": 90, "include_drivers": True})]
    if re.search(r"(highest|most|top|largest)\b.*\bgross profit|gross profit\b.*\b(highest|most|top)", t):
        return [("get_product_performance", {"sort": "profit"})]
    if re.search(r"(high|strong)\b.*\b(revenue|sales)\b.*\b(low|poor|thin|weak)\b.*\bmargin", t):
        return [("get_product_performance", {"sort": "revenue", "flag": "low_margin_high_sales"})]
    if re.search(r"products?\b.*\b(most|highest|top)\b.*\b(revenue|sales)|(drive|driving|generate)\w*\b.*\bmost (revenue|sales)", t):
        return [("get_product_performance", {"sort": "revenue"})]
    if re.search(r"(high|unusual|rising|most)\w*\b.*\breturn rates?|products?\b.*\breturn", t):
        return [("get_product_performance", {"sort": "returns", "flag": "high_return"})]
    if re.search(r"segment|repeat[- ]purchase|repeat (customers|buyers)|loyal", t):
        return [("get_customer_retention", {})]
    if re.search(r"incident|outage|website (issue|problem|bug)|downtime", t):
        return [("get_incidents", {"status": "open"} if re.search(r"\bopen\b|unresolved|ongoing", t) else {})]
    rising = re.search(r"(increas|ris|grow|spik)\w*\b.*\b(support|tickets|complaints)", t)
    if rising or re.search(r"respond|response time|first response|resolution time|resolve tickets|csat|satisfaction", t):
        if rising:
            return [("get_support_summary", {"days": 30}), ("get_courier_performance", {"days": 30})]
        return [("get_support_summary", {"days": 60})]
    if re.search(r"contradict|assumptions?\b.*\b(wrong|false|later|turned out|disproved)|claims?\b.*\b(wrong|false)", t):
        return [("search_discussions", {"verification": "contradicted", "decisions_only": True, "limit": 8}),
                ("get_decision_history", {"query": "assumption", "limit": 3})]
    if re.search(r"who (disagreed|opposed|objected|pushed back|recommended|proposed|suggested|argued)|what did .{0,40}\bsay\b", t):
        subj = _subject(conn, msg)
        return [("get_decision_history", {"query": subj, "limit": 3} if subj else {"limit": 3}),
                ("search_discussions", {"query": subj, "limit": 8} if subj else {"limit": 8})]
    if re.search(r"(discussed|said|talked|conversation|thread)\b.*\babout|discussions? (about|on|of)", t):
        subj = _subject(conn, msg)
        return [("search_discussions", {"query": subj, "limit": 8} if subj else {"limit": 8}),
                ("get_decision_history", {"query": subj, "limit": 3} if subj else {"limit": 3})]
    if re.search(r"mistakes?\b.*\brepeat|repeat\w*\b.*\bmistake", t):
        return [("get_decision_history", {"outcome_class": "failure"}), ("get_alerts", {}), ("get_risks", {})]
    if re.search(r"decisions?\b.*\b(worse than expected|underperform|below expectation|disappoint|fell short)", t):
        return [("get_decision_history", _with_cat({"outcome_class": "failure", "limit": 5}, t)),
                ("get_decision_history", _with_cat({"outcome_class": "partial", "limit": 5}, t))]
    if re.search(r"decisions?\b.*\b(greatest|biggest|largest|most)\b.*\b(positive|impact|success|benefit)|most successful decisions|best decisions", t):
        return [("get_decision_history", _with_cat({"outcome_class": "success", "limit": 6}, t))]
    if re.search(r"decisions?\b.*\b(review(ed)? again|revisit|re-?examine|reconsider)|(reconsider|revisit)\b.*\bdecisions?", t):
        return [("get_decision_history", _with_cat({"outcome_class": "partial", "limit": 5}, t)),
                ("get_decision_history", _with_cat({"outcome_class": "failure", "limit": 4}, t))]
    if re.search(r"decisions?\b.*\b(lack\w*|insufficient|without|little|no)\b.*\bevidence|unevaluable|could not be evaluated", t):
        return [("get_decision_history", _with_cat({"outcome_class": "unevaluable", "limit": 6}, t))]
    if re.search(r"decisions?\b.*\b(reversed|overturned|undone|rolled back)", t):
        return [("get_decision_history", _with_cat({"outcome_class": "reversed", "limit": 6}, t))]
    if re.search(r"decisions? (has|have|did|made by)|decisions?\b.*\b(made|taken)\b.*\b(turn(ed)? out|work)", t):
        dept = re.search(r"(marketing|finance|sales|support|inventory|procurement|warehouse|delivery|website|management)", t)
        return [("get_decision_history", {"query": dept.group(1), "limit": 6} if dept else {"limit": 6})]
    if re.search(r"(outcome|result) of|how did .* turn out|did .{3,80}\b(work|succeed|pay off)|was .{3,80}\b(a )?(success|successful|failure|mistake)"
                 r"|what did we decide|decided about|why (did we|was|were) .{3,80}\b(stop|roll(ed)? back|reverse|cancel|drop)", t):
        subj = _subject(conn, msg)
        return [("get_decision_history", {"query": subj, "limit": 4} if subj else {"limit": 4}),
                ("search_discussions", {"query": subj, "limit": 6} if subj else {"limit": 6})]
    if re.search(r"campaign|paid search|\broas\b|return on ad|paying back|pay back|conversion|marketing performance"
                 r"|(cut|reduce|increase)\b.*\b(search|marketing|ad)\b.*\bspend", t):
        calls = [("get_marketing_performance", {})]
        if re.search(r"should we|cut|reduce|increase", t):
            calls.append(("get_decision_history", {"query": "search" if "search" in t else "marketing", "limit": 3}))
        return calls
    if re.search(r"net revenue|gross revenue|gross margin|margins? trend|average order value|\baov\b|refund rate|acquisition cost|\bcac\b"
                 r"|operating (profit|loss|expenses)|contribution margin|profit and loss|\bp&l\b|spend on marketing|marketing (spend|expenditure) "
                 r"(compared|vs|versus|relative)|how many orders|orders did we|summary of the business|business summary|for the ceo", t):
        calls = [("get_financials", {"days": 30})]
        if re.search(r"summary|ceo", t):
            calls += [("get_alerts", {"min_severity": "high"}), ("get_support_summary", {"days": 30})]
        return calls
    return None


def _carrier_name(conn: Connection | None, msg: str) -> str | None:
    """A courier of this organisation named in the message (from its own shipments)."""
    if conn is None:
        return None
    try:
        names = [r[0] for r in conn.execute(text("select distinct carrier from ss.shipments")).all()]
    except Exception:
        conn.rollback()
        return None
    low = msg.lower()
    return next((n for n in sorted(names, key=len, reverse=True) if n and n.lower() in low), None)


def _other_org_named(conn: Connection | None, t: str) -> str | None:
    """The name of ANOTHER configured organisation mentioned in the question (names are already public via
    /api/auth/orgs). Only its name is used; nothing is read from its database."""
    if conn is None:
        return None
    try:
        from ..orgs import listing
        mine = org_scope(conn)
        for o in listing():
            if o["key"] == mine:
                continue
            words = [w for w in re.findall(r"[a-z]{4,}", o["name"].lower()) if w not in ("simulated", "private", "limited", "threads")]
            if o["key"].lower() in t or any(re.search(r"\b" + re.escape(w) + r"\b", t) for w in words[:2]):
                return o["name"]
    except Exception:
        conn.rollback()
    return None


_DECISION_CATEGORY = [(r"supplier|vendor|sourcing", "supplier_selection"), (r"procure|purchase order|\bpo\b", "procurement"),
                      (r"courier|delivery partner|carrier|logistics", "delivery_partner"), (r"pric", "pricing"),
                      (r"promotion|discount|\bsale\b", "promotions"), (r"marketing|campaign|ad spend|advertis", "marketing_allocation"),
                      (r"inventory|stock|reorder", "inventory"), (r"website|checkout|release", "website"), (r"hir|staff|headcount", "hiring"),
                      (r"return(s)? policy|returns", "returns_policy"), (r"retention|win-?back|loyalty", "retention"),
                      (r"launch", "product_launch"), (r"discontinu", "discontinuation"), (r"cost control|cut costs|saving", "cost_control")]


def _decision_category(t: str) -> str | None:
    for pat, cat in _DECISION_CATEGORY:
        if re.search(pat, t):
            return cat
    return None


def _with_cat(args: dict, t: str) -> dict:
    cat = _decision_category(t)
    return {**args, "category": cat} if cat else args


_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _outside_records(conn: Connection | None, t: str) -> str | None:
    """A period named in the question that lies wholly outside this organisation's records (None if none / unknown).
    Questions explicitly about forecasts are left to the forecast tools, which state their own horizon."""
    if conn is None or re.search(r"forecast|predict|expected|projection", t):
        return None
    from datetime import date
    try:
        s = ops.sim(conn)
    except Exception:
        conn.rollback()
        return None
    start, end = s["sim_start"], s["sim_as_of"]
    if not start:
        return None
    for m in re.finditer(r"\b(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?(20\d\d)\b", t):
        y = int(m.group(2))
        if m.group(1):
            mo = _MONTHS[m.group(1)]
            first = date(y, mo, 1)
            last = date(y + (mo == 12), mo % 12 + 1, 1)
            if first > end or last <= start:
                return m.group(0)
        elif y > end.year or y < start.year:
            return m.group(0)
    if re.search(r"\bnext year\b|\blast year\b", t):
        return re.search(r"next year|last year", t).group(0)
    return None


def _txt(v, n: int = 260) -> str:
    """Render a free-form record field (string, list or object) compactly."""
    if v is None or v == [] or v == {}:
        return ""
    if isinstance(v, list):
        s = "; ".join(_txt(x, n) for x in v if x not in (None, "", [], {}))
    elif isinstance(v, dict):
        s = ", ".join(f"{k.replace('_', ' ')}: {_txt(x, n)}" for k, x in v.items() if x not in (None, "", [], {}))
    else:
        s = str(v)
    s = s.strip().rstrip(".")
    return s if len(s) <= n else s[: n - 1] + "…"


def _p(v) -> str:
    return "n/a" if v is None else f"{v:+}%"


def _compose_business(name: str, r: dict, msg: str) -> list[str] | None:
    """Labelled sentences for the business tools; None when `name` is not one of them."""
    t = msg.lower()
    out: list[str] = []
    if name == "explain_data_limits":
        return [FACT + r["message"]]
    if name == "get_financials":
        c, p = r["current"], r["previous"]
        if not c["orders"] and not c["gross_revenue"]:
            return [f"{FACT}No orders are recorded between {c['start']} and {c['end']}, so there is no revenue to report for that window."]
        out.append(f"{FACT}{c['start']} to {c['end']}: gross revenue {_fmt_inr(c['gross_revenue'])}, discounts {_fmt_inr(c['discounts'])}, "
                   f"net sales {_fmt_inr(c['net_sales'])}, refunds {_fmt_inr(c['refunds'])} (from {c['refund_source']}), "
                   f"net revenue {_fmt_inr(c['net_revenue'])} ({_p(r['change_pct'].get('net_revenue'))} vs {_fmt_inr(p['net_revenue'])} in "
                   f"{p['start']} to {p['end']}). Gross profit {_fmt_inr(c['gross_profit'])} (gross margin {c['gross_margin_pct']}% of net revenue). "
                   f"{c['orders']} orders, AOV {_fmt_inr(c['aov'])}; {c['cancelled_orders']} cancelled orders are excluded from revenue.")
        extra = []
        if c["contribution_margin"] is not None:
            extra.append(f"contribution margin {_fmt_inr(c['contribution_margin'])} after marketing {_fmt_inr(c['marketing_spend'])}, "
                         f"courier {_fmt_inr(c['courier_cost'])} and gateway fees {_fmt_inr(c['gateway_fees'])}")
        elif c["marketing_spend"] is not None:
            extra.append(f"marketing spend {_fmt_inr(c['marketing_spend'])}")
        if c["operating_profit"] is not None:
            extra.append(f"operating expenses {_fmt_inr(c['operating_expenses'])}, operating profit {_fmt_inr(c['operating_profit'])}")
        if c["cac"] is not None:
            extra.append(f"CAC {_fmt_inr(c['cac'])} ({c['new_customers']} new customers)")
        if c["repeat_customer_share_pct"] is not None:
            extra.append(f"{c['repeat_customer_share_pct']}% of orders from returning customers")
        if extra:
            joined = "; ".join(extra)
            out.append(FACT + joined[0].upper() + joined[1:] + ".")
        for note in r.get("notes") or []:
            out.append("Not available: " + note)
        wr = r.get("weeks_ranked")
        if wr:
            def fmt(w):
                return f"week ending {w['week_end']} {_fmt_inr(w['net_revenue'])}"
            out.append(f"{FACT}Strongest of the last {wr['weeks_considered']} weeks by net revenue: " + "; ".join(fmt(w) for w in wr["strongest"])
                       + ". Weakest: " + "; ".join(fmt(w) for w in wr["weakest"]) + ".")
        d = r.get("drivers")
        if d:
            ns = d["net_sales"]
            direction = "fell" if (ns["change"] or 0) < 0 else "rose"
            out.append(f"{FACT}Net sales {direction} from {_fmt_inr(ns['previous'])} to {_fmt_inr(ns['current'])} ({_p(ns['change_pct'])}); "
                       f"orders {d['orders']['previous']} → {d['orders']['current']} ({_p(d['orders']['change_pct'])}), AOV "
                       f"{_fmt_inr(d['aov']['previous'])} → {_fmt_inr(d['aov']['current'])} ({_p(d['aov']['change_pct'])}); discount rate "
                       f"{d['discount_rate_pct']['previous']}% → {d['discount_rate_pct']['current']}%.")
            neg = [x for x in d["by_category"] if (x["change"] or 0) < 0][:3]
            pos = [x for x in d["by_category"] if (x["change"] or 0) > 0][-2:]
            if neg:
                out.append(f"{FACT}Categories that shrank most: " + "; ".join(
                    f"{x['key']} {_fmt_inr(x['previous'])} → {_fmt_inr(x['current'])} ({_p(x['change_pct'])})" for x in neg) + ".")
            if pos:
                out.append(f"{FACT}Categories that grew: " + "; ".join(f"{x['key']} ({_p(x['change_pct'])})" for x in pos) + ".")
            src = {x["key"]: x for x in d["by_source"]}
            if "campaign-attributed" in src:
                x = src["campaign-attributed"]
                out.append(f"{FACT}Campaign-attributed net sales {_fmt_inr(x['previous'])} → {_fmt_inr(x['current'])} ({_p(x['change_pct'])}).")
            if (ns["change"] or 0) < 0:
                oc, ac = d["orders"]["change_pct"] or 0, d["aov"]["change_pct"] or 0
                out.append(f"{INFER}The decline is mainly {'volume-driven (fewer orders)' if abs(oc) >= abs(ac) else 'price/mix-driven (lower order value)'}"
                           + (f", concentrated in {', '.join(x['key'] for x in neg[:2])}" if neg else "")
                           + ". The records show where it fell, not why customers bought less; check the campaign, incident and delivery facts below.")
            elif "declin" in t or "drop" in t or "fell" in t or "fall" in t:
                lead = (f"{FACT}Direct answer: net sales did not decline over this window; they rose {_p(ns['change_pct'])}, so there is no "
                        "decline to explain.")
                worse = [f"AOV {_p(d['aov']['change_pct'])}" if (d["aov"]["change_pct"] or 0) < 0 else None,
                         f"discount rate {d['discount_rate_pct']['previous']}% → {d['discount_rate_pct']['current']}%"
                         if (d["discount_rate_pct"]["current"] or 0) > (d["discount_rate_pct"]["previous"] or 0) else None,
                         f"gross margin {_p(r['change_pct'].get('gross_margin_pct'))}" if (r["change_pct"].get("gross_margin_pct") or 0) < 0 else None]
                worse = [w for w in worse if w]
                if worse:
                    lead += " What did weaken: " + ", ".join(worse) + "."
                out.insert(0, lead)
        return out
    if name == "get_product_performance":
        items = r["items"]
        if "contribution" in t:
            out.append("Not available: contribution margin per product is not recorded (marketing, courier and gateway costs are not "
                       "allocated to products), so products are compared on gross margin.")
        if not items:
            return [f"{FACT}No product matches that in {r['window'][0]} to {r['window'][1]}"
                    + (f" (rule: {next(iter(r['flag_rules'].values()))})" if r.get("flag") else "") + "."]
        lab = {"gross_profit": "gross profit", "net_sales": "net sales", "margin_pct": "margin", "return_rate_pct": "return rate"}[r["sort"]]
        head = (f"Products flagged {r['flag'].replace('_', ' ')} ({next(iter(r['flag_rules'].values()))})" if r.get("flag")
                else f"Top products by {lab}")
        out.append(f"{FACT}{head}, {r['window'][0]} to {r['window'][1]}: " + "; ".join(
            f"{i['name']} — gross profit {_fmt_inr(i['gross_profit'])} on net sales {_fmt_inr(i['net_sales'])} ({i['margin_pct']}% margin, {i['units']} units)"
            for i in items[:5]) + f". All products: net sales {_fmt_inr(r['totals']['net_sales'])}, margin {r['totals']['margin_pct']}%.")
        if not r.get("flag") and r["flagged"].get("low_margin_high_sales"):
            out.append(f"{FACT}High sales but low margin: " + ", ".join(r["flagged"]["low_margin_high_sales"][:4]) + ".")
        return out
    if name == "get_customer_retention":
        if not r["customers_with_orders"]:
            return [f"{FACT}No customer orders are recorded, so retention cannot be assessed."]
        sg = r["segments"]
        out.append(f"{FACT}{r['customers_with_orders']} customers have ordered: {sg['repeat']} repeat, {sg['new']} new (first order ≤ 30 days), "
                   f"{sg['inactive']} inactive (no order in 90 days), {sg['churn_risk']} at churn risk, {sg['high_value']} high-value, "
                   f"{sg['discount_sensitive']} discount-sensitive, {sg['high_returns']} with high returns.")
        drift = [x for x in r["inactivity_by_segment"] if x["change_pts"] is not None]
        if drift:
            x = drift[0]
            out.append(f"{FACT}By customer segment, '{x['segment']}' moved most towards inactivity: {x['inactive_pct_now']}% inactive now vs "
                       f"{x['inactive_pct_30d_ago']}% 30 days earlier ({x['change_pts']:+} pts)."
                       + (" Others: " + "; ".join(f"{y['segment']} {y['inactive_pct_now']}% ({y['change_pts']:+} pts)" for y in drift[1:4]) + "." if len(drift) > 1 else ""))
        if r["high_value_at_risk"]:
            out.append(f"{FACT}High-value customers at risk: " + "; ".join(
                f"{c['code']} ({_fmt_inr(c['net_sales'])} lifetime, last order {c['last_order']}: {c['reasons'][0]})" for c in r["high_value_at_risk"][:5]) + ".")
        if r["monthly_repeat_rate"]:
            m = r["monthly_repeat_rate"][-1]
            out.append(f"{FACT}Repeat-purchase rate in {m['month']}: {m['repeat_purchase_rate_pct']}% of ordering customers had ordered before.")
        out.append(f"{INFER}Churn risk is a rule on recorded behaviour ({r['rules']['churn_risk']}), not a prediction model.")
        return out
    if name == "get_relevant_precedents":
        if not r["precedents"]:
            return [f"{FACT}None of today's top risks ({'; '.join(x['title'] for x in r['risks_considered'][:3])}) matches an earlier decision "
                    "with a recorded outcome, so there is no precedent on record to apply."]
        out.append(f"{FACT}Today's top risks: " + "; ".join(f"[{x['severity']}] {x['title']}" for x in r["risks_considered"][:3]) + ".")
        for x in r["precedents"][:4]:
            out.append(f"{FACT}Precedent for “{x['risk']}” ({x['match']}): decision #{x['decision_id']} on {x['date']} by {x['owner']}: "
                       f"{x['title']}. Outcome: {x['outcome_class']}" + (f" — {_txt(x['actual_outcome'], 220)}" if x.get("actual_outcome") else "")
                       + (f". Lesson recorded: {_txt(x['lessons'], 260)}" if x.get("lessons") else "") + ".")
        out.append(f"{INFER}These decisions concern the same product, supplier or category as a current risk, so their recorded lessons are "
                   "the most directly comparable evidence; they are precedents, not predictions for this case.")
        return out
    if name == "get_marketing_performance":
        tt = r["totals"]
        if not tt["campaigns"]:
            return [f"{FACT}No marketing campaigns or ad spend are recorded for this organisation, so marketing performance cannot be assessed."]
        out.append(f"{FACT}{tt['campaigns']} campaigns: spend {_fmt_inr(tt['spend'])}, {tt['attributed_orders']} attributed orders, attributed net sales "
                   f"{_fmt_inr(tt['attributed_net_sales'])} (attributed (last-touch), not accounting revenue), ROAS {tt['roas']}, CAC {_fmt_inr(tt['cac'])}.")
        if r["channels"]:
            out.append(f"{FACT}By channel: " + "; ".join(f"{c['channel']} spend {_fmt_inr(c['spend'])}, ROAS {c['roas']}, CAC {_fmt_inr(c['cac'])}"
                                                        for c in r["channels"][:4]) + ".")
        fl = r["flagged"]
        for key, label in (("roas_below_1_5", "ROAS below 1.5"), ("high_traffic_low_conversion", "High traffic but low conversion"),
                           ("rising_cac", "Rising CAC (second half vs first half of the campaign)")):
            if fl.get(key):
                out.append(f"{FACT}{label}: {', '.join(fl[key][:4])}.")
        if r.get("sort") == "roas" and r["campaigns"]:
            out.insert(0, f"{FACT}Highest return on spend (campaigns with {r['ranking_rule']}): " + "; ".join(
                f"{c['name']} ({c['code']}): ROAS {c['roas']}, {c['new_customers']} new customers, CAC {_fmt_inr(c['cac']) if c['cac'] is not None else 'n/a'}, "
                f"attributed net sales {_fmt_inr(c['attributed_net_sales'])} on spend {_fmt_inr(c['spend'])}" for c in r["campaigns"][:3]) + ".")
            out.insert(1, "Not available: lifetime profit per acquired customer is not computed; ROAS on attributed (last-touch) net sales "
                          "and CAC are the closest recorded measures.")
        return out
    if name == "get_courier_performance":
        cs = r["carriers"]
        if not cs:
            return [f"{FACT}No shipments are recorded for orders placed {r['window'][0]} to {r['window'][1]}."]
        worst = sorted(cs, key=lambda x: -(x["late_rate_pct"] or 0))
        out.append(f"{FACT}Orders placed {r['window'][0]} to {r['window'][1]}: overall late rate {r['overall_late_rate_pct']}%. By carrier (worst first): "
                   + "; ".join(f"{x['carrier']} {x['late_rate_pct']}% late of {x['shipments']}, failed/RTO {x['failed_rto_rate_pct']}%, "
                               f"{x['late_delivery_tickets']} delivery tickets, refunds on affected orders {_fmt_inr(x['refunds_on_affected_orders'])}"
                               + (f", avg cost {_fmt_inr(x['avg_cost'])}" if x["avg_cost"] is not None else "")
                               for x in worst[:4]) + ".")
        claimed = re.search(r"(most reliable|best|fastest|always on time|never late|reliable)", t)
        for x in cs:
            if claimed and x["carrier"].lower() in t and x["carrier"] in (r["underperforming"] or []):
                out.append(f"{FACT}You described {x['carrier']} as {claimed.group(1)} — the records say otherwise: {x['late_rate_pct']}% of its "
                           f"deliveries were late against {r['overall_late_rate_pct']}% overall, the worst of the carriers listed.")
        if r["underperforming"]:
            out.append(f"{INFER}{', '.join(r['underperforming'])} meet{'s' if len(r['underperforming']) == 1 else ''} the underperformance rule "
                       f"({r['definitions']['underperforming']}).")
        else:
            out.append(f"{INFER}No carrier meets the underperformance rule ({r['definitions']['underperforming']}); {worst[0]['carrier']} has the highest late rate.")
        return out
    if name == "get_support_summary":
        tt = r["totals"]
        if not tt["tickets"] and not tt["previous_tickets"]:
            return [f"{FACT}No support tickets are recorded in {r['window'][0]} to {r['window'][1]} or the window before."]
        out.append(f"{FACT}{tt['tickets']} tickets in {r['window'][0]} to {r['window'][1]} vs {tt['previous_tickets']} in the previous {r['days']} days "
                   f"({_p(tt['change_pct'])}); {tt['open_backlog']} open or escalated now, {tt['escalated']} escalated in the window"
                   + (f", median resolution {tt['median_resolution_hours']} h" if tt["median_resolution_hours"] is not None else "")
                   + (f", median first response {tt['median_first_response_hours']} h" if tt["median_first_response_hours"] is not None else "")
                   + (f", CSAT {tt['csat_avg']} from {tt['csat_responses']} responses" if tt["csat_avg"] is not None else "") + ".")
        if r["biggest_increases"]:
            out.append(f"{FACT}Biggest increases: " + "; ".join(f"{c['category'].replace('_', ' ')} {c['previous']} → {c['tickets']}"
                                                                for c in r["biggest_increases"][:4]) + ".")
        if r["backlog_by_department"] and re.search(r"department|workload|backlog|unresolved", t):
            top = r["backlog_by_department"][0]
            out.append(f"{FACT}{top['department']} has the largest open support backlog: {top['open']} tickets"
                       + (f" ({top['escalated']} escalated)" if top.get("escalated") else "") + ".")
        if r["backlog_by_department"]:
            out.append(f"{FACT}Open backlog by department: " + "; ".join(f"{d['department']} {d['open']} (oldest {d['oldest_days']} days)"
                                                                        for d in r["backlog_by_department"][:4]) + ".")
        if r["root_causes"]:
            out.append(f"{FACT}Recorded root causes: " + "; ".join(f"{c['root_cause']} ({c['tickets']})" for c in r["root_causes"][:4]) + ".")
        if r["biggest_increases"] and (tt["change_pct"] or 0) > 0:
            out.append(f"{INFER}The increase is concentrated in {', '.join(c['category'].replace('_', ' ') for c in r['biggest_increases'][:2])}; "
                       "see the courier and incident facts for the operational side.")
        return out
    if name == "get_incidents":
        if not r["items"]:
            return [f"{FACT}No {r['status'] + ' ' if r['status'] else ''}incidents are recorded."]
        out.append(f"{FACT}{r['count']} {r['status'] + ' ' if r['status'] else ''}incidents; most recent: " + "; ".join(
            f"[{x['severity']}, {x['status']}] {x['title']} ({x['opened_at'][:10]}, owner {x['owner'] or 'unassigned'}"
            + (f", root cause: {_txt(x['root_cause'], 120)}" if x["root_cause"] else "") + ")" for x in r["items"][:4]) + ".")
        return out
    if name == "get_decision_history":
        if not r["decisions"]:
            what = {"failure": "failed ", "pending": "pending ", "success": "successful "}.get(r.get("outcome_class") or "", "")
            return [f"{FACT}I found no recorded {what}decision" + (f" about '{r['query']}'" if r.get("query") else "")
                    + ". I won't reconstruct a decision or its reasons that aren't on record."]
        for d in r["decisions"][:3 if r.get("outcome_class") is None else 4]:
            s = (f"{FACT}On {d['date']}, {d['owner']} ({d['owner_title']}) decided: {d['title']}. "
                 + (f"Recommended by {', '.join(d['recommended_by'])}. " if d["recommended_by"] else "")
                 + (f"Opposed by {', '.join(d['opposed_by'])}. " if d["opposed_by"] else "")
                 + f"Recorded rationale: {_txt(d['rationale'])}."
                 + (f" Alternatives considered: {_txt(d['alternatives'])}." if d.get("alternatives") else "")
                 + (f" Assumptions: {_txt(d['assumptions'], 200)}." if d.get("assumptions") else "")
                 + (f" Evidence cited: {_txt(d['evidence'], 200)}." if d.get("evidence") else "")
                 + (f" Expected: {_txt(d['expected_outcome'], 200)}." if d.get("expected_outcome") else "")
                 + (f" Actual outcome ({d['outcome_class'] or d['outcome_status']}): {_txt(d['actual_outcome'], 240)}." if d.get("actual_outcome")
                    else f" Outcome: {d['outcome_class'] or d['outcome_status']}.")
                 + (f" Variance: {_txt(d['variance'], 160)}." if d.get("variance") else "")
                 + (f" Lessons: {_txt(d['lessons'], 240)}." if d.get("lessons") else "")
                 + f" [source: {d['source_ref']}]")
            out.append(s)
            for q in d.get("discussion", [])[:2]:
                out.append(f"Statement (not a fact; {q['verification']}): {q['author']} ({q['stance']}) said “{q['said'][:180]}”.")
        if re.search(r"repeat\w*\b.*\bmistake", t):
            out.append(f"{INFER}Compare these recorded lessons with the current alerts and risks below; the records cannot by themselves "
                       "establish that a current plan repeats an earlier mistake.")
        return out
    if name == "search_discussions":
        if not r["items"]:
            return ["I found no internal discussion posts on that."]
        out.append("From internal discussions (statements, not facts): " + " ".join(
            f"[{x['date']}] {x['author']} ({x['stance'] or 'comment'}; {x['verification']}): {x['subject']} — {x['body'][:160]}"
            for x in r["items"][:3]))
        return out
    if name == "get_revenue_forecast":
        if not r.get("found"):
            return [r["message"]]
        f = r["forecast"]
        lvl = f"{f['interval_level'] * 100:.0f}% " if f.get("interval_level") else ""
        out.append(f"{FCAST}company revenue for {f['target_start']} to {f['target_end']} ({f['horizon_days']} days, issued {f['issued_as_of'][:10]}, "
                   f"model {f['model_version']}): {_fmt_inr(f['predicted_value'])}"
                   + (f", {lvl}interval {_fmt_inr(f['interval_low'])} to {_fmt_inr(f['interval_high'])}" if f.get("interval_low") is not None else "")
                   + f". {r['measure']}")
        if re.search(r"four weeks|4 weeks|month|28 days|30 days", t) and f["horizon_days"] < 28:
            out.append(f"The ledger's revenue forecasts cover {f['horizon_days']} days, so I can't give a four-week figure; I won't extrapolate "
                       "a short-horizon forecast silently.")
        tr = r.get("track_record") or {}
        if tr.get("evaluated"):
            out.append(f"{FACT}{tr['evaluated']} earlier revenue forecasts have been scored against actuals (synthetic historical replay).")
        return out
    if name == "get_bestseller_supply":
        if not r.get("found"):
            return [r["message"]]
        b, st, cs = r["bestseller"], r["stock"], r["current_supplier"]
        out.append(f"{FACT}Bestseller: {b['name']} ({b['sku']}), {b['units']} units and net sales {_fmt_inr(b['net_sales'])} in 90 days.")
        if st:
            nr = st.get("next_receipt")
            out.append(f"{FACT}Stock: {st['available']} available, {st['inbound']} inbound, ~{st['avg_daily_demand_28d']}/day demand, "
                       f"{st['days_of_cover'] or 0} days of cover, status {st['status'].replace('_', ' ')}"
                       + (f"; next receipt {nr['po_no']} ({nr['qty']} units) promised {nr['promised_on']}." if nr else "; no open purchase order."))
        if cs:
            out.append(f"{FACT}Supplier {cs['name']}: on time {cs['on_time_rate_90d']}% over 90 days (trend {cs['trend']}), "
                       f"{cs['pos_late_open']} open POs overdue, base lead time {cs['base_lead_days']} days.")
        alts = r["alternative_suppliers_same_category"]
        if alts:
            out.append(f"{FACT}Other suppliers in {b['category']}: " + "; ".join(f"{a['name']} {a['on_time_rate_90d']}% on time" for a in alts) + ".")
        if st and cs:
            cover = st["days_of_cover"] or 0
            if cover < (cs["base_lead_days"] or 0) + 7:
                out.append(f"{INFER}Stock covers fewer days than the supplier's lead time plus a week, so a reorder is due whichever supplier is used.")
            else:
                out.append(f"{INFER}Stock cover exceeds the lead time plus a week, so there is time to decide before reordering.")
            better = [a for a in alts if (a["on_time_rate_90d"] or 0) >= 90]
            if (cs["on_time_rate_90d"] or 100) < 80 and better:
                out.append(f"{INFER}The current supplier's on-time record is weak and {better[0]['name']} has a better record in this category; "
                           "test a switch with a supplier-change scenario before deciding. Management decides.")
            else:
                out.append(f"{INFER}The current supplier's record alone does not justify a switch. Management decides.")
        return out
    return None


def _fmt_inr(v) -> str:
    try:
        return "₹" + f"{float(v):,.0f}"
    except (TypeError, ValueError):
        return str(v)


_BUSINESS_TOOLS = {"explain_data_limits", "get_relevant_precedents", "get_financials", "get_product_performance", "get_customer_retention", "get_marketing_performance",
                   "get_courier_performance", "get_support_summary", "get_incidents", "get_decision_history", "search_discussions",
                   "get_revenue_forecast", "get_bestseller_supply"}


def _compose(msg: str, results: list[tuple[str, dict]], labelled: bool = False) -> str:
    # Replies to business questions label every statement with its basis (fact / inference / forecast /
    # assumption / hypothetical); existing single-purpose replies keep their established wording.
    labelled = labelled or any(n in _BUSINESS_TOOLS for n, _ in results)
    parts: list[str] = []
    for name, r in results:
        if r.get("error"):
            parts.append(f"I couldn't complete {name.replace('_', ' ')}: {r['error']}")
            continue
        if name == "get_risks" and re.search(r"caus|why|reason|driv|behind", msg.lower()):
            r = {**r, "explain": True}
        biz = _compose_business(name, r, msg)
        if biz is not None:
            parts.extend(biz)
            continue
        before = len(parts)
        _compose_one(name, r, parts)
        if labelled:
            prefix = FCAST if name == "get_forecasts" else "" if name in ("run_hypothetical_scenario", "simulate_demand_supply_shock",
                                                                            "create_decision_review") else FACT
            for i in range(before, len(parts)):
                if prefix and not parts[i].startswith(("Fact", "Forecast", "Inference", "Hypothetical", "Assumption")):
                    parts[i] = prefix + parts[i]
    if labelled and any(n in ("run_hypothetical_scenario",) for n, _ in results):
        parts.append("Hypothetical simulation results are not forecasts or records and were not written to any business table.")
    return "\n\n".join(parts).replace("….", "…") if parts else "I don't have records that answer that."


def _compose_one(name: str, r: dict, parts: list[str]) -> None:
    if True:
        if name == "create_decision_review":
            parts.append(r["recommendation"])
            for c in r.get("challenges") or []:
                if c["verdict"] in ("contradicted", "partly_supported", "not_supported"):
                    parts.append(f"You said \u201c{c['claim']}\u201d \u2014 the records say otherwise: {c['detail']}"
                                 if c["verdict"] == "contradicted" else f"On \u201c{c['claim']}\u201d: {c['detail']}")
            best = next((o for o in r.get("options") or [] if o.get("recommended")), None)
            if best and len(r.get("options") or []) > 1:
                parts.append(f"Of the {len(r['options'])} options compared, the strongest on the records is: {best['label']}.")
            if r.get("risks"):
                parts.append("Key risks: " + "; ".join(f"{x['title']} — {x['detail']}" for x in r["risks"][:3]))
            if r.get("alternatives"):
                parts.append("Alternatives: " + " ".join(f"({i+1}) {a}" for i, a in enumerate(r["alternatives"][:3])))
            if r.get("missing_information"):
                parts.append("Missing information: " + " ".join(r["missing_information"]))
            parts.append("This review has been recorded in the Decision Room; the final decision is yours.")
        elif name == "get_inventory":
            if r.get("found") is False:
                parts.append(r["message"])
            elif r.get("product"):
                p = r["product"]
                nr = p.get("next_receipt")
                parts.append(f"{p['name']} ({p['sku']}): {p['available']} units available ({p['on_hand']} on hand, {p['reserved']} reserved), "
                             f"demand ~{p['avg_daily_demand_28d']}/day over 28 days, so about {p['days_of_cover'] or 0} days of cover — status {p['status'].replace('_', ' ')}."
                             + (f" Next receipt {nr['po_no']} ({nr['qty']} units) is promised {nr['promised_on']}." if nr else " There is no open purchase order."))
            else:
                s = r["summary"]
                top = "; ".join(f"{i['name']} ({i['available']} left, {i['days_of_cover'] or 0} days cover)" for i in r["items"][:5])
                parts.append(f"{s['stockout_skus']} SKUs are out of stock and {s['at_risk_skus']} are at risk. Most urgent: {top}.")
        elif name == "get_supplier_status":
            if r.get("found") is False:
                parts.append(r["message"])
            elif r.get("supplier"):
                s = r["supplier"]
                late = r.get("late_purchase_orders", [])
                parts.append(f"{s['name']} ({s.get('city','')}): on time {s.get('on_time_rate_90d')}% over 90 days (prior 45 days {s.get('on_time_prior_90d')}%, "
                             f"recent 45 days {s.get('on_time_recent_45d')}%, trend {s.get('trend')}), average delay {s.get('avg_delay_days_90d')} days, "
                             f"{s.get('pos_late_open')} open POs overdue."
                             + (" Recent late POs: " + ", ".join(f"{p['po_no']} ({p['delay_days']}d)" for p in late[:4]) + "." if late else ""))
                if r.get("related_memory"):
                    parts.append("From memory: " + " ".join(f"[{m['date']}] {m['title']}{' — ' + m['outcome'] if m.get('outcome') else ''}." for m in r["related_memory"][:3]))
            else:
                worst = [s for s in r["suppliers"] if s["on_time_rate_90d"] is not None][:3]
                parts.append("Least reliable suppliers over 90 days: " + "; ".join(
                    f"{s['name']} {s['on_time_rate_90d']}% on time ({s['trend']}), {s['pos_late_open']} open POs overdue" for s in worst) + ".")
        elif name == "search_memory":
            if not r["items"]:
                parts.append("I found nothing in organisational memory matching that. I won't guess at history that isn't recorded.")
            else:
                parts.append("From organisational memory: " + " ".join(
                    f"[{m['date']}, {m['kind']}] {m['title']}: {m['description'][:260]}{' Outcome: ' + m['outcome'] if m.get('outcome') else ''}"
                    for m in r["items"][:3]))
        elif name == "get_commitments":
            od = [c for c in r["items"] if c["overdue_days"] > 0]
            parts.append(f"{r['count']} commitments are open" + (f", {len(od)} overdue: " + "; ".join(
                f"{c['description'][:90]} ({c['owner']['name']}, due {c['due_on']}, {c['overdue_days']} days overdue)" for c in od[:4]) if od else "") + ".")
        elif name == "get_risks":
            parts.append("Top risks: " + "; ".join(f"[{x['severity']}] {x['title']}" for x in r["risks"][:5]) + ".")
            if r.get("explain"):
                parts.extend(f"{x['title']}: {x['detail']}" for x in r["risks"][:3] if x.get("detail"))
        elif name == "get_business_metrics":
            t = r["totals"]
            parts.append(f"Last {r['window_days']} days to {r['as_of']}: revenue {_fmt_inr(t['revenue'])} ({t['growth_pct']:+}% vs prior period), "
                         f"{t['orders']} orders, AOV {_fmt_inr(t['aov'])}, gross margin {t['gross_margin_pct']}%, returns-adjusted revenue "
                         f"{_fmt_inr(t['returns_adjusted_revenue'])}; late deliveries {r['fulfilment']['late_rate']}%." if t.get("growth_pct") is not None else
                         f"Revenue {_fmt_inr(t['revenue'])}, {t['orders']} orders.")
        elif name == "get_forecasts":
            for d in r.get("track_record", []):
                m, b = d.get("model") or {}, d.get("baselines") or {}
                key = next((k for k in ("mae", "brier", "MAE", "Brier") if k in m), next(iter(m), None))
                if key:
                    bl = ", ".join(f"{bn} {bv.get(key)}" for bn, bv in b.items() if isinstance(bv, dict) and key in bv)
                    parts.append(f"{d['domain'].replace('_', ' ')} forecasts: {d['evaluated']} evaluated of {d['predictions']}; model {key} {m[key]}"
                                 + (f" vs baselines {bl}" if bl else "") + ".")
            if r.get("recent_predictions"):
                p = r["recent_predictions"][0]
                val = f"probability {float(p['predicted_prob']):.0%}" if p.get("predicted_prob") is not None else f"value {p.get('predicted_value')}"
                parts.append(f"Most recent: a {p['domain']} prediction issued {p['issued_as_of'][:10]} for {p['target_start']}–{p['target_end']} ({val}), status {p['evaluation_status'].replace('_', ' ')}.")
            parts.append("These are scores on synthetic historical replay, not real-world validation.")
        elif name == "explain_stockout_root_cause":
            if r.get("found") is False:
                parts.append(r["message"])
            elif not r["episodes"]:
                parts.append(f"{r['product']['name']} has had no stockout episodes in the recorded period.")
            else:
                e = max(r["episodes"], key=lambda x: x["days"])
                parts.append(f"{r['product']['name']} was out of stock on {r['stockout_days_total']} days across {r['stockout_episodes_total']} episodes. "
                             f"The longest ran {e['start']} to {e['end']} ({e['days']} days). Causes, strongest first: "
                             + " ".join(f"({i+1}) {c['title']}: {c['detail']}" for i, c in enumerate(e["causes"][:3]))
                             + (" Consequences: " + " ".join(c["detail"] for c in e["consequences"]) if e["consequences"] else ""))
                if e["memory"]:
                    parts.append("Recorded at the time: " + " ".join(f"[{m['date']}] {m['title']}." for m in e["memory"][:3]))
        elif name in ("run_hypothetical_scenario", "simulate_demand_supply_shock"):
            if r.get("found") is False:
                parts.append(r["message"])
            else:
                parts.append("Hypothetical (simulated, not a forecast): " + r["summary"]
                             + (" Assumptions: " + " ".join(r["assumptions"][:2]) if r.get("assumptions") else ""))
        elif name == "get_alerts":
            if not r["alerts"]:
                parts.append("There are no active alerts at this severity.")
            else:
                parts.append(f"{r['count']} active alerts. Most important: " + "; ".join(
                    f"[{x['severity']}{', forecast' if x['basis'] == 'forecast' else ''}] {x['title']} — {x['recommended_response'] or ''}".strip(" —")
                    for x in r["alerts"][:4]) + ".")
        elif name == "recall_decisions":
            if not r["decisions"]:
                parts.append("I found no recorded decision matching that, so I can't say why it was made. I won't reconstruct a reason that isn't on record.")
            else:
                for d in r["decisions"][:2]:
                    parts.append(f"On {d['date']}, {d['owner']} decided: {d['title']}. Recorded rationale: {d['rationale']}"
                                 + (f" Alternatives considered: {d['alternatives_considered']}" if d.get("alternatives_considered") else "")
                                 + (f" Outcome ({d['outcome_status']}): {d['actual_outcome']}" if d.get("actual_outcome") else f" Outcome: {d['outcome_status']}.")
                                 + f" [source: {d['source_ref']}]")


def _collect_evidence(results: list[tuple[str, dict]]) -> list[dict]:
    ev: list[dict] = []
    for _, r in results:
        for e in r.get("evidence", []) or []:
            if e not in ev:
                ev.append(e)
    return ev[:25]


def chat(conn: Connection, user: dict, message: str, conversation_id: str | None, channel: str, org: str, as_of: str) -> dict:
    cid = _conversation(conn, user, conversation_id, channel)
    history = _history(conn, cid)
    conn.execute(text("insert into ss.messages(conversation_id, role, content) values (cast(:c as uuid), 'user', :m)"), {"c": cid, "m": message})
    conn.commit()

    traces: list[dict] = []
    results: list[tuple[str, dict]] = []
    reply: str | None = None
    provider_used = "deterministic"
    s = get_settings()
    chain = provider_chain()
    import time as _time
    key = (org_scope(conn), user["role"], " ".join(message.lower().split()), as_of, channel)
    hit = _CACHE.get(key) if not history else None
    if hit and _time.monotonic() - hit[0] < CACHE_TTL_S:
        cached = hit[1]
        traces = [{"tool": "cache", "args": {}, "summary": "served from response cache (same question, same data)", "duration_ms": 0}] + cached["tool_calls"]
        reply, results, provider_used = cached["reply"], [("cache", {"evidence": cached["evidence"]})], cached["provider"]
        chain = []
    for llm in chain:
        if reply:
            break
        if not provider_available(llm):
            traces.append({"tool": "llm", "args": {}, "summary": f"{llm.name} cooling off after a recent failure; skipped", "duration_ms": 0})
            continue
        try:
            msgs = [{"role": "system", "content": SYSTEM.format(org=org, as_of=as_of) + f"\nChannel: {channel}. User role: {user['role']}."}]
            msgs += history + [{"role": "user", "content": message}]
            specs = T.openai_tool_specs(user["role"])
            import time as _time
            deadline = _time.monotonic() + s.llm_total_budget_s
            for _ in range(s.llm_max_tool_rounds):
                remaining = deadline - _time.monotonic()
                if remaining < 3:
                    raise TimeoutError("LLM time budget exhausted")
                out = llm.chat(msgs, specs, min(s.llm_timeout_s, remaining))
                calls = out.get("tool_calls") or []
                if not calls:
                    reply = (out.get("content") or "").strip()
                    break
                msgs.append({"role": "assistant", "content": out.get("content") or "", "tool_calls": calls})
                for c in calls[:4]:
                    try:
                        args = json.loads(c["function"].get("arguments") or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    res, tr = T.execute(conn, user, c["function"]["name"], args)
                    conn.commit()
                    traces.append(tr); results.append((c["function"]["name"], res))
                    msgs.append({"role": "tool", "tool_call_id": c.get("id", c["function"]["name"]), "name": c["function"]["name"],
                                 "content": json.dumps(res, default=str)[:12000]})
            if reply:
                provider_used = f"{llm.name}:{llm.model}"
                record_success(llm)
        except Exception as e:  # provider failure → next provider, then the deterministic planner
            record_failure(llm, e)
            traces.append({"tool": "llm", "args": {}, "summary": f"{llm.name} unavailable ({type(e).__name__}); used deterministic planner"
                           if llm is chain[-1] else f"{llm.name} unavailable ({type(e).__name__}); trying next provider", "duration_ms": 0})
            reply = None
    if not reply:
        results_det: list[tuple[str, dict]] = []
        context = next((h["content"] for h in reversed(history) if h["role"] == "user"), "")
        plan = _plan(message, user["role"], conn, context)
        for name, args in plan:
            res, tr = T.execute(conn, user, name, args)
            conn.commit()
            traces.append(tr); results_det.append((name, res))
        results += results_det
        reply = _compose(message, results_det, labelled=getattr(plan, "business", False))
        provider_used = "deterministic"

    evidence = _collect_evidence(results)
    used = {t["tool"] for t in traces}
    if not history and not (used & _WRITE_TOOLS) and "cache" not in used and provider_used != "deterministic":
        _CACHE[key] = (_time.monotonic(), {"reply": reply, "tool_calls": traces, "evidence": evidence, "provider": provider_used})
        if len(_CACHE) > 500:
            _CACHE.pop(next(iter(_CACHE)))
    conn.execute(text("""insert into ss.messages(conversation_id, role, content, tool_trace, provider)
                         values (cast(:c as uuid), 'assistant', :m, cast(:t as jsonb), :p)"""),
                 {"c": cid, "m": reply, "t": json.dumps(traces, default=str), "p": provider_used})
    conn.commit()
    return {"conversation_id": cid, "reply": reply, "tool_calls": traces, "evidence": evidence, "provider": provider_used}
