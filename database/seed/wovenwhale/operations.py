"""Day-by-day operational simulation of WovenWhale (Simulated).

The loop runs strictly forward in time. On each day: management decisions due that day
take effect (see policies.py), cancellations, supplier receipts and return restocks are
processed, campaigns deliver clicks and conversions, customers place orders against the
stock that actually exists (unavailable sizes become lost sales or backorders), the
warehouse dispatches within capacity, planners raise purchase orders on Mondays and
Thursdays, and an end-of-day product-level inventory snapshot is taken.
"""
from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict, deque

import numpy as np

from . import config as C
from . import policies
from .world import build_campaigns, day_ts, new_customer

L_RES, L_BACK, L_CANC, L_DISP = 1, 2, 4, 5
CAMP_CAL = 0.34     # calibration of campaign conversion volume
NEW_SHARE_CAL = 0.4
REPEAT_CAL = 1.07
NEW_PER_DAY = 1.6


class Order:
    __slots__ = ("oid", "no", "t", "sec", "cust", "chan", "l0", "l1", "unres", "status", "ready_t", "elig_t", "disp_t",
                 "cancel_reason", "had_back", "promo", "camp", "pay", "method", "fails", "dup", "ship", "first", "wholesale",
                 "cancel_t", "gross", "disc", "net", "fee", "device", "session_src", "release", "fail_reasons", "ship_state", "final")


class State:
    pass


def _norm(x):
    s = x.sum()
    return x / s if s > 0 else np.full(len(x), 1.0 / len(x))


def promo_list(S):
    return S.promos


def simulate(W) -> State:
    S = State()
    S.W = W
    prods, T, days, start = W["prods"], W["T"], W["days"], W["start"]
    P = len(prods)
    scale = W["scale"]
    ss = W["ss"].spawn(8)
    r_ord, r_sup, r_ship, r_misc, r_camp, r_pol = [np.random.default_rng(s) for s in ss[:6]]
    S.rng_pol = r_pol
    S.T, S.P, S.days, S.start, S.prods = T, P, days, start, prods
    S.by_sku = W["by_sku"]
    S.pidx = {p.sku: i for i, p in enumerate(prods)}
    S.cust = W["cust"]
    S.camps = build_campaigns(W)
    S.promos = [dict(code=x[0], name=x[1], start=x[2], end=x[3], pct=x[4], scope=x[5], up=x[6], owner=x[7], why=x[8], kind=x[9],
                     dec=None) for x in C.PROMOS]
    # ── policy hooks (changed by decisions) ──
    S.price = [p.price for p in prods]
    S.price_hist = [[(0, p.price)] for p in prods]
    S.base_price = [p.price for p in prods]
    S.cover_mult = [1.0] * P
    S.safety = [4.0] * P
    S.sup_cur = [p.sup for p in prods]
    S.plate_mult = defaultdict(lambda: 1.0)
    S.fam_mult = defaultdict(lambda: 1.0)
    S.carrier_w = [c[1] for c in C.CARRIERS]
    S.size_fix = [1.0] * P
    S.archived = [None] * P
    S.cap_add = 0
    S.courier_rate = 1.0
    S.decisions = []
    S.pending_effects = defaultdict(list)
    S.qbatch_t = None
    S.quarantine_t = None
    S.hero = S.pidx[C.HERO_SKU]
    S.qsku = S.pidx[C.QUALITY_SKU]
    S.launch_t = [(p.launched - start).days for p in prods]
    S.launched = [p.launched <= start for p in prods]
    # ── inventory state (variant level) ──
    V = len(W["variants"])
    S.vprod = [0] * (V + 1)
    S.vsize = [""] * (V + 1)
    for v in W["variants"]:
        S.vprod[v[0]] = v[1] - 1
        S.vsize[v[0]] = v[3]
    S.von = [0] * (V + 1)
    S.vres = [0] * (V + 1)
    S.vback = [deque() for _ in range(V + 1)]
    S.vback_units = [0] * (V + 1)
    S.inbound = [0] * P
    base_rate = _base_rates(W)
    S.base_rate = base_rate
    for i, p in enumerate(prods):
        if not S.launched[i]:
            continue
        tot = int(math.ceil(base_rate[i] * p.init_cover))
        for v, share in zip(p.vids, p.curve):
            S.von[v] = int(round(tot * share)) + 1
    # ── bookkeeping ──
    S.LO, S.LP, S.LV, S.LQ, S.LS, S.LPRICE, S.LDISC = [], [], [], [], [], [], []
    S.orders: list[Order] = []
    S.units = np.zeros((P, T))          # units ordered (all orders placed), retail + wholesale
    S.units_retail = np.zeros((P, T))
    S.lost = np.zeros((P, T))
    S.rev = np.zeros((P, T))            # line totals of orders placed (net of discount)
    S.cogs = np.zeros((P, T))
    S.avail = np.zeros((P, T), dtype=int)
    S.onhand = np.zeros((P, T), dtype=int)
    S.snaps = []
    S.sale_mv = defaultdict(int)
    S.ret_mv = defaultdict(int)
    S.rcpt_mv = []
    S.adj_mv = []
    S.pos = []
    S.arrivals = defaultdict(list)
    S.restock = defaultdict(list)
    S.cancel_sched = defaultdict(list)
    S.dock_sched = defaultdict(list)
    S.dock = deque()
    S.dock_len = [0] * T
    S.disp_count = [0] * T
    S.return_specs = []
    S.lam_sched = defaultdict(list)
    S.camp_daily = []                   # (campaign idx, t, spend, impressions, clicks)
    S.camp_conv = defaultdict(int)
    S.abandoned = []                    # (t, sec, cust idx or None, chan, camp idx or None, kind)
    S.oos_sessions = []                 # (t, sec, product idx, cust idx or None, camp)
    S.cust_last = defaultdict(lambda: -999)
    S.cust_orders = defaultdict(int)
    S.cust_spend = defaultdict(float)
    S.deliv = []                        # (final_t, carrier, late_days, failed attempts, cust)
    S.po_count = [0] * P
    NCmax = len(S.cust) + int(4200 * scale) + 50
    S.lam = np.zeros(NCmax)
    S.lam_base = np.zeros(NCmax)
    for i, c in enumerate(S.cust):
        S.lam[i] = S.lam_base[i] = c["lam"]
    S.hv_churned = []
    S.kind_count = defaultdict(int)
    oid = 0
    disp_cap_base = 95
    camps = S.camps
    pop = np.array([p.pop for p in prods])
    catseason = W["cat_season"]
    conv_day = _conv_by_day(W)
    S.conv_day = conv_day

    def price_at(i):
        return S.price[i]

    def active_promos(d):
        return [k for k, pr in enumerate(S.promos) if pr["start"] <= d <= pr["end"]]

    def promo_covers(pr, i, wholesale):
        if pr["kind"] == "trade":
            return wholesale
        if pr["kind"] == "coupon":
            return not wholesale
        return (not wholesale) and (pr["scope"] is None or pr["scope"] == prods[i].cat)

    def fill_backlog(v, t):
        dq = S.vback[v]
        while dq:
            li = dq[0]
            if S.LS[li] != L_BACK:
                dq.popleft()
                continue
            q = S.LQ[li]
            if S.von[v] - S.vres[v] >= q:
                dq.popleft()
                S.LS[li] = L_RES
                S.vres[v] += q
                S.vback_units[v] -= q
                o = S.orders[S.LO[li]]
                o.unres -= 1
                if o.unres == 0 and o.status == "backordered":
                    set_ready(o, t)
            else:
                break

    def set_ready(o, t):
        o.ready_t = t
        o.status = "placed"
        u = r_ord.random()
        h = (0 if u < 0.5 else 1) if o.t == t else (0 if u < 0.4 else 1)
        if o.pay == "cod" and o.t == t:
            h = max(h, 1)       # COD needs next-morning approval
        if o.t == t and o.sec > 13 * 3600:
            h = max(h, 1)       # same-day dispatch only for orders placed before 13:00
        o.elig_t = t + h
        S.dock_sched[t + h].append(o)

    def schedule_cancel(o, ct, reason):
        if o.cancel_t is None or ct < o.cancel_t:
            o.cancel_t, o.cancel_reason = ct, reason
            if ct < T:
                S.cancel_sched[ct].append(o)

    def plan_shipment(o, t):
        c = S.cust[o.cust]
        d = days[t]
        u = r_ship.random(16)
        w = np.array(S.carrier_w, dtype=float)
        ci = int(np.searchsorted(np.cumsum(w / w.sum()), u[0], side="right"))
        ci = min(ci, len(C.CARRIERS) - 1)
        zone = c["zone"]
        zr = S.zone_route.get(zone)
        if zr and u[11] < zr[1]:
            ci = [x[0] for x in C.CARRIERS].index(zr[0])
        car = C.CARRIERS[ci]
        promised = days[o.t] + dt.timedelta(days=1 + C.SLA[zone] + (3 if o.had_back else 0))
        wait = max(0, t - (o.elig_t if o.elig_t is not None else t))
        pl = car[2] + 0.03 * min(wait, 4)
        pf = car[3]
        delay_scale = 4
        if car[0] == C.DEGRADED_CARRIER and d >= C.COURIER_DEGRADE:
            if d < C.COURIER_PARTIAL_RECOVERY:
                pl, pf, delay_scale = pl + 0.27, pf * 3.0, 6
            else:
                pl, pf, delay_scale = pl + 0.17, pf * 2.2, 5
        if d.month in (7, 8):
            pl += 0.03
        if C.D(2026, 10, 10) <= d <= C.D(2026, 11, 9):
            pl += 0.04
            pf *= 1.25
        if o.pay == "cod":
            pf *= 1.6
        transit = C.TRANSIT[zone] + (1 if u[1] < 0.3 else 0)
        delay = 0
        if u[2] < pl:
            delay = 1 + int(min(u[2] / pl, 0.999) * delay_scale)
        att1 = t + transit + delay
        attempts = [att1]
        fails = 0
        final_t, rto_t, rto_back_t = None, None, None
        if u[3] < pf:
            fails = 1
            if u[4] < 0.55:
                final_t = att1 + 1
                attempts.append(att1 + 1)
            else:
                fails = 2
                attempts.append(att1 + 1)
                if u[5] < 0.45:
                    final_t = att1 + 2
                    attempts.append(att1 + 2)
                else:
                    fails = 3
                    attempts.append(att1 + 2)
                    rto_t = att1 + 3
                    rto_back_t = rto_t + 4 + int(u[6] * 4)
        else:
            final_t = att1
        units = sum(S.LQ[li] for li in range(o.l0, o.l1) if S.LS[li] == L_DISP)
        zf = {"local": 0.8, "metro": 1.0, "tier2": 1.15, "remote": 1.45}[zone]
        cost = car[4] * zf * (1 + 0.12 * (units - 1)) + (28 if o.pay == "cod" else 0)
        cost *= S.courier_rate
        if rto_t is not None:
            cost *= 1.9
        o.ship = dict(carrier=car[0], prefix=car[5], zone=zone, promised=promised, disp_t=t, att=attempts, fails=fails,
                      final_t=final_t, rto_t=rto_t, rto_back_t=rto_back_t, delay=delay,
                      pick_sec=9 * 3600 + int(u[7] * 4 * 3600), ship_sec=14 * 3600 + int(u[8] * 4 * 3600),
                      deliv_sec=10 * 3600 + int(u[9] * 9 * 3600), cost=round(cost, 2), city=c["city"], units=units)
        late_days = max(0, (days[final_t] - promised).days) if final_t is not None and final_t < T else 0
        if final_t is not None and final_t < T:
            S.deliv.append((final_t, car[0], late_days, fails, o.cust, o.oid))
        # customer experience feeds back into repeat propensity
        bad = (final_t is not None and late_days >= 2) or fails >= 2
        when = final_t if final_t is not None else (rto_t or att1)
        if bad and u[10] < 0.7 and when < T:
            S.lam_sched[when].append((o.cust, 0.45))
        if rto_back_t is not None and rto_back_t < T:
            for li in range(o.l0, o.l1):
                if S.LS[li] == L_DISP:
                    S.restock[rto_back_t].append((S.LV[li], S.LQ[li], "rto"))
        # returns
        if final_t is not None and final_t < T:
            late = late_days > 0
            for li in range(o.l0, o.l1):
                if S.LS[li] != L_DISP:
                    continue
                i, v = S.LP[li], S.LV[li]
                pr = prods[i]
                ur = r_ship.random(5)
                size = S.vsize[v]
                pret = 0.068 * C.CAT_RETURN[pr.cat] * {"S": 1.15, "M": 0.95, "L": 0.95, "XL": 1.05, "XXL": 1.2}[size]
                pret *= 1.3 if late else 1.0
                pret *= 2.6 if c.get("hiret") else 1.0
                if o.wholesale:
                    pret *= 0.15
                probs = list(C.RETURN_BASE_P)
                probs[0] *= S.size_fix[i]
                defect = (i == S.qsku and size == "XL" and S.qbatch_t is not None and t >= S.qbatch_t
                          and (S.quarantine_t is None or t < S.quarantine_t))
                if defect:
                    pret = 0.58
                    probs = [0.6, 0.0, 0.4, 0, 0, 0, 0]
                else:
                    pret *= (probs[0] / C.RETURN_BASE_P[0]) * C.RETURN_BASE_P[0] + (1 - C.RETURN_BASE_P[0])
                    if late:
                        probs[5] += 0.12
                    if S.pack_damage(t):
                        probs[3] *= 1.8
                if ur[0] < pret:
                    s = sum(probs)
                    acc, ri = 0.0, 0
                    for ri, pp in enumerate(probs):
                        acc += pp / s
                        if ur[1] < acc:
                            break
                    reason = C.RETURN_REASONS[ri]
                    req_t = final_t + 1 + int(ur[2] * 10)
                    rcv_t = req_t + 3 + int(ur[3] * 4)
                    rejected = ur[4] < 0.04 and reason in ("size_issue", "changed_mind", "not_as_pictured")
                    restockable = (not rejected) and reason in ("size_issue", "changed_mind", "late_delivery", "not_as_pictured") and not defect
                    if req_t < T:
                        S.return_specs.append(dict(o=o, li=li, req_t=req_t, rcv_t=rcv_t, reason=reason, rejected=rejected,
                                                   defect=defect, final_t=final_t, restock=restockable,
                                                   req_sec=9 * 3600 + int(ur[3] * 11 * 3600), u=float(ur[4])))
                        if restockable and rcv_t < T:
                            S.restock[rcv_t].append((v, S.LQ[li], "return"))

    def dispatch(o, t):
        for li in range(o.l0, o.l1):
            if S.LS[li] == L_RES:
                v, q = S.LV[li], S.LQ[li]
                S.von[v] -= q
                S.vres[v] -= q
                S.LS[li] = L_DISP
                S.sale_mv[(S.vprod[v], t)] += q
        o.status = "shipped"
        o.disp_t = t
        plan_shipment(o, t)

    S.pack_damage = lambda t: False
    pol = policies.Policies(S)
    S.pol = pol
    hour_w = np.array(C.HOUR_W, dtype=float)
    hour_w /= hour_w.sum()

    # ───────────────────────── day loop ─────────────────────────
    for t in range(T):
        d = days[t]
        touched = set()
        # launches: opening stock arrives on launch day
        for i, p in enumerate(prods):
            if not S.launched[i] and p.launched == d:
                S.launched[i] = True
                touched.update(_launch_receipt(S, i, t, base_rate[i]))
        pol.before_day(t)
        for (ci, mult) in S.lam_sched.pop(t, []):
            S.lam[ci] *= mult
        for o in S.cancel_sched.pop(t, []):
            if o.cancel_t != t or o.status not in ("placed", "backordered"):
                continue
            o.status = "cancelled"
            for li in range(o.l0, o.l1):
                v, q = S.LV[li], S.LQ[li]
                if S.LS[li] == L_RES:
                    S.vres[v] -= q
                    touched.add(v)
                elif S.LS[li] == L_BACK:
                    S.vback_units[v] -= q
                if S.LS[li] in (L_RES, L_BACK):
                    S.LS[li] = L_CANC
        for po in S.arrivals.pop(t, []):
            i = po["p"]
            for v, q in po["split"]:
                S.von[v] += q
                touched.add(v)
            S.inbound[i] -= po["qty"]
            S.rcpt_mv.append((t, i, po["qty"], f"PO-{po['id']:04d}", po["id"]))
            if i == S.qsku and S.qbatch_t is None and C.D(2026, 7, 28) <= d <= C.D(2026, 8, 25):
                S.qbatch_t = t
        for (v, q, kind) in S.restock.pop(t, []):
            S.von[v] += q
            S.ret_mv[(S.vprod[v], t)] += q
            touched.add(v)
        # stock adjustments (cycle counts) and damage write-offs
        au = r_misc.random((P, 4))
        for i in range(P):
            if not S.launched[i]:
                continue
            p = prods[i]
            if au[i, 0] < 0.0035:
                v = p.vids[int(au[i, 1] * len(p.vids))]
                dlt = 1 + int(au[i, 1] * 7) % 2
                if au[i, 2] > 0.55 or S.von[v] - S.vres[v] < dlt:
                    S.von[v] += dlt
                    S.adj_mv.append((t, i, dlt, "adjustment", "CYCLE-COUNT"))
                else:
                    S.von[v] -= dlt
                    S.adj_mv.append((t, i, -dlt, "adjustment", "CYCLE-COUNT"))
                touched.add(v)
            if au[i, 3] < 0.0016:
                v = p.vids[int(au[i, 2] * len(p.vids))]
                if S.von[v] - S.vres[v] >= 1:
                    S.von[v] -= 1
                    S.adj_mv.append((t, i, -1, "write_off", "DAMAGE"))
        if S.quarantine_t == t:
            for v in prods[S.qsku].vids:
                if S.vsize[v] == "XL":
                    q = S.von[v] - S.vres[v]
                    if q > 0:
                        S.von[v] -= q
                        S.adj_mv.append((t, S.qsku, -q, "write_off", "QC-QUARANTINE"))
        for v in sorted(touched):
            fill_backlog(v, t)

        # ── demand side ──
        actp = active_promos(d)
        promo_up = np.ones(P)
        site_promo = 0.0
        for k in actp:
            pr = S.promos[k]
            if pr["kind"] != "promo":
                continue
            if pr["scope"] is None:
                site_promo = 1.0
                promo_up *= pr["up"]
            else:
                site_promo = max(site_promo, 0.35)
                for i, p in enumerate(prods):
                    if p.cat == pr["scope"]:
                        promo_up[i] *= pr["up"]
        launched = np.array([1.0 if S.launched[i] else 0.0 for i in range(P)])
        pf = np.array([(S.price[i] / S.base_price[i]) ** prods[i].elastic for i in range(P)])
        cs = np.array([catseason[p.cat][t] for p in prods])
        w = pop * cs * promo_up * pf * launched
        w0 = pop * launched
        DI = float(w.sum() / max(w0.sum(), 1e-9))
        wn = _norm(w)
        S.wn_today = wn
        seas = float(W["season"][t])
        intents = []
        # campaigns: spend, clicks, conversions
        for k, cp in enumerate(camps):
            if not (cp["start"] <= d <= cp["end"]):
                continue
            u = r_camp.random(4)
            festive_boost = 1.0 + 0.35 * _festive(d) if cp["channel"] in ("paid_search", "instagram", "influencer") else 1.0
            spend = cp["spend"] * S.fam_mult[cp["family"]] * festive_boost * (0.85 + 0.3 * u[0]) * scale
            if spend <= 0:
                continue
            age = (d - cp["start"]).days + (cp["start"] - start).days
            cpc = cp["cpc"] * (1 + cp["growth"] * age / 30.0) * (0.9 + 0.2 * u[1])
            clicks = max(1, int(spend / cpc))
            impr = max(clicks, int(clicks / (C.CTR[cp["channel"]] * (0.8 + 0.4 * u[2]))))
            S.camp_daily.append((k, t, round(spend, 2), impr, clicks))
            if cp["mode"] == "inc":
                webapp = cp["channel"] != "marketplace"
                lam_c = clicks * cp["cvr"] * CAMP_CAL * math.sqrt(seas) * (DI ** 0.3) * (1.0 if webapp else 1.0)
                n = int(r_ord.poisson(lam_c))
                for _ in range(n):
                    intents.append(dict(kind="camp", camp=k))
        # organic repeat & organic new
        promo_boost = 1.0 + 2.0 * site_promo
        nc = len(S.cust)
        lam_eff = S.lam[:nc].copy()
        if site_promo:
            disc_mask = np.array([c["disc"] for c in S.cust], dtype=bool)
            lam_eff[disc_mask] *= promo_boost
        lam_eff[W["wh_ids"]] = 0.0
        n_rep = int(r_ord.poisson(REPEAT_CAL * lam_eff.sum() * seas * math.sqrt(DI)))
        for _ in range(n_rep):
            intents.append(dict(kind="repeat"))
        n_new = int(r_ord.poisson(NEW_PER_DAY * scale * seas * math.sqrt(DI)))
        for _ in range(n_new):
            intents.append(dict(kind="new"))
        for wo in pol.wholesale_orders(t):
            intents.append(wo)
        # times
        m = len(intents)
        if m:
            secs = (r_ord.choice(24, size=m, p=hour_w) * 3600 + r_ord.integers(0, 3600, m)).tolist()
            for it, s_ in zip(intents, secs):
                it["sec"] = int(s_)
            if any(it["kind"] == "wholesale" for it in intents):
                for it in intents:
                    if it["kind"] == "wholesale":
                        it["sec"] = 11 * 3600 + int(r_ord.integers(0, 3 * 3600))
            order_ix = sorted(range(m), key=lambda j: (intents[j]["sec"], j))
        else:
            order_ix = []
        cum = np.cumsum(lam_eff)
        claim_camps = [k for k, cp in enumerate(camps) if cp["mode"] == "claim" and cp["start"] <= d <= cp["end"]]
        for j in order_ix:
            it = intents[j]
            u = r_ord.random(12)
            kind = it["kind"]
            camp = it.get("camp")
            cp = camps[camp] if camp is not None else None
            # who
            cust_i, new_src = None, None
            if kind == "wholesale":
                cust_i = it["cust"]
            elif kind == "new" or (kind == "camp" and u[0] < cp["new"] * NEW_SHARE_CAL):
                new_src = "organic" if kind == "new" else "camp"
            else:
                if cp is not None and cp["code"] in ("EM-WINBACK-LAPSED", "WA-REENGAGE-90D"):
                    cust_i = pol.pick_lapsed(t, cp["code"], u[1])
                if cust_i is None:
                    if cum[-1] <= 0:
                        new_src = "organic"
                    else:
                        cust_i = int(np.searchsorted(cum, u[1] * cum[-1], side="right"))
                        cust_i = min(cust_i, nc - 1)
            # channel
            if kind == "wholesale":
                chan = "wholesale"
            elif cp is not None and cp["channel"] == "marketplace":
                chan = "marketplace"
            elif cust_i is not None:
                pref = S.cust[cust_i]["pref"]
                chan = pref if pref in ("web", "app", "marketplace") else "web"
                if cp is not None and chan == "marketplace":
                    chan = "web"
            else:
                chan = ["web", "app", "marketplace"][int(np.searchsorted([0.52, 0.84], u[2], side="right"))] if cp is None else \
                    ("app" if u[2] < 0.35 else "web")
            ts = day_ts(start, t, it["sec"])
            rel, conv, payadd = W["release_at"](ts)
            # a broken checkout (release defect) loses some web/app orders outright; a better release adds a few
            if chan in ("web", "app") and conv < 1.0 and u[3] > conv:
                S.abandoned.append((t, it["sec"], cust_i, chan, camp, "payment_failed", rel))
                continue
            # lines
            if kind == "wholesale":
                lines = it["lines"]
            else:
                nl = 1 + int(u[4] > 0.46) + int(u[4] > 0.82)
                lines = []
                chosen = set()
                if cp is not None and cp["focus"]:
                    fidx = [i for i, p in enumerate(prods) if (p.sku in cp["focus"] or p.cat in cp["focus"]) and S.launched[i]]
                    if fidx:
                        fw = _norm(np.array([wn[i] for i in fidx]) + 1e-9)
                        i0 = fidx[int(np.searchsorted(np.cumsum(fw), u[5], side="right")) if u[5] < 1 else 0]
                        i0 = min(i0, P - 1)
                        chosen.add(i0)
                        lines.append(i0)
                cumw = np.cumsum(wn)
                tries = 0
                while len(lines) < nl and tries < 8:
                    tries += 1
                    i = int(np.searchsorted(cumw, r_ord.random() * cumw[-1], side="right"))
                    i = min(i, P - 1)
                    if i in chosen or not S.launched[i]:
                        continue
                    chosen.add(i)
                    lines.append(i)
                picked = []
                for i in lines:
                    vi = min(int(np.searchsorted(np.cumsum(prods[i].curve), r_ord.random(), side="right")), len(prods[i].vids) - 1)
                    picked.append((i, prods[i].vids[vi], 2 if r_ord.random() < 0.07 else 1))
                lines = picked
            # allocate
            alloc = []
            unres = 0
            for (i, v, q) in lines:
                dq = S.vback[v]
                while dq and S.LS[dq[0]] != L_BACK:
                    dq.popleft()
                if not dq and S.von[v] - S.vres[v] >= q:
                    S.vres[v] += q
                    alloc.append((i, v, q, L_RES))
                elif kind == "wholesale" or r_ord.random() < 0.36:
                    alloc.append((i, v, q, L_BACK))
                    unres += 1
                else:
                    S.lost[i, t] += q
                    if cust_i is not None or new_src:
                        S.oos_sessions.append((t, it["sec"], i, cust_i, camp))
            if not alloc:
                continue
            # create the customer now that a purchase happens
            if cust_i is None:
                src = None
                if new_src == "camp":
                    src = C.CHANNEL_ACQ[cp["channel"]]
                elif chan == "marketplace":
                    src = "marketplace"
                else:
                    src = ["direct", "referral", "google", "facebook", "instagram", "whatsapp"][
                        int(np.searchsorted(np.cumsum([.34, .2, .22, .08, .11, .05]), u[6], side="right")) % 6]
                cid = len(S.cust) + 1
                c = new_customer(W["r_cust"], cid, d, W["city_w"], start, channel=src,
                                 pref=("marketplace" if chan == "marketplace" else chan))
                S.cust.append(c)
                cust_i = cid - 1
                if cust_i >= len(S.lam):
                    S.lam = np.concatenate([S.lam, np.zeros(len(S.lam))])
                    S.lam_base = np.concatenate([S.lam_base, np.zeros(len(S.lam_base))])
                nm = getattr(S, "newcust_mult", None)
                if nm and t >= nm[0]:
                    c["lam"] *= nm[1]
                S.lam[cust_i] = S.lam_base[cust_i] = c["lam"]
                nc = len(S.cust)
                lam_eff = np.append(lam_eff, 0.0)
                cum = np.append(cum, cum[-1] if len(cum) else 0.0)
            oid += 1
            o = Order()
            o.oid, o.t, o.sec, o.cust, o.chan = oid, t, it["sec"], cust_i, chan
            o.no = f"WW{d:%y%m%d}-{oid:05d}"
            o.l0 = len(S.LO)
            o.wholesale = kind == "wholesale"
            o.first = S.cust_orders[cust_i] == 0 and S.cust[cust_i]["acq"] >= start
            o.camp = camp
            if camp is None and chan in ("web", "app") and claim_camps:
                for k in claim_camps:
                    if (camps[k]["family"] == "RT-APP") != (chan == "app") and camps[k]["family"].startswith("RT-"):
                        continue
                    if r_ord.random() < camps[k]["claim"]:
                        o.camp = k
                        break
            o.release = rel if chan in ("web", "app") else None
            for (i, v, q, st) in alloc:
                S.LO.append(oid - 1)
                S.LP.append(i)
                S.LV.append(v)
                S.LQ.append(q)
                S.LS.append(st)
                S.LPRICE.append(int(round(S.price[i] * 100)))
                S.LDISC.append(0)
                if st == L_BACK:
                    S.vback[v].append(len(S.LO) - 1)
                    S.vback_units[v] += q
            o.l1 = len(S.LO)
            o.unres = unres
            o.had_back = unres > 0
            o.status = "backordered" if unres else "placed"
            o.ready_t = o.elig_t = o.disp_t = o.cancel_t = None
            o.cancel_reason = None
            o.ship = None
            _price_order(S, o, actp, promo_covers, u[7])
            # payment
            if o.wholesale:
                o.pay, o.method = "prepaid", "bank_transfer"
            elif chan == "marketplace":
                o.pay, o.method = "prepaid", "wallet"
            else:
                cod_p = 0.45 if o.net < 2500 * 100 else 0.30
                if u[8] < cod_p:
                    o.pay, o.method = "cod", "cod"
                else:
                    o.pay = "prepaid"
                    o.method = ["upi", "card", "netbanking", "wallet"][int(np.searchsorted([0.58, 0.83, 0.90], u[9], side="right"))]
            pfail = 0.10 * S.pay_fail_mult + payadd
            o.fails = 0
            o.fail_reasons = []
            if o.pay == "prepaid" and not o.wholesale and chan != "marketplace":
                while o.fails < 2 and r_ord.random() < (pfail if o.fails == 0 else pfail * 0.6):
                    o.fails += 1
                    o.fail_reasons.append(_fail_reason(payadd, r_ord.random()))
            o.dup = bool(o.pay == "prepaid" and not o.wholesale and chan != "marketplace" and u[10] < 0.009)
            o.device = "mobile" if chan == "app" else ["mobile", "desktop", "tablet"][int(np.searchsorted([0.66, 0.95], u[11], side="right"))]
            S.orders.append(o)
            S.kind_count[kind + ("_new" if o.first else "")] += 1
            S.cust_orders[cust_i] += 1
            S.cust_last[cust_i] = t
            S.cust_spend[cust_i] += o.net / 100.0
            if camp is not None:
                S.camp_conv[(camp, t)] += 1
            for li in range(o.l0, o.l1):
                i = S.LP[li]
                S.units[i, t] += S.LQ[li]
                if not o.wholesale:
                    S.units_retail[i, t] += S.LQ[li]
                S.rev[i, t] += (S.LPRICE[li] * S.LQ[li] - S.LDISC[li]) / 100.0
                S.cogs[i, t] += prods[i].cost * S.LQ[li]
            # cancellations
            uc = r_ord.random(4)
            if o.pay == "cod" and uc[0] < 0.03:
                schedule_cancel(o, t + 1, "cod_rejected")
            elif uc[1] < 0.018:
                schedule_cancel(o, t + 1, "customer_cancelled")
            if o.had_back and uc[2] < 0.42:
                schedule_cancel(o, t + 6 + int(uc[3] * 15), "backorder_wait")
            if unres == 0:
                set_ready(o, t)
        # ── dispatch ──
        for o in sorted(S.dock_sched.pop(t, []), key=lambda x: x.oid):
            S.dock.append(o)
        cap = (50 if d.weekday() == 6 else disp_cap_base) + S.cap_add
        k = 0
        while S.dock and k < cap:
            o = S.dock.popleft()
            if o.status != "placed":
                continue
            dispatch(o, t)
            k += 1
        S.disp_count[t] = k
        S.dock_len[t] = sum(1 for o in S.dock if o.status == "placed")
        # ── purchasing (planner runs Monday and Thursday) ──
        if d.weekday() in (0, 3):
            for i in range(P):
                _maybe_reorder(S, i, t, r_sup)
        # ── end-of-day snapshot ──
        for i, p in enumerate(prods):
            if not S.launched[i]:
                continue
            oh = sum(S.von[v] for v in p.vids)
            rs = sum(S.vres[v] for v in p.vids)
            S.snaps.append((t, i, oh, rs, oh - rs, S.inbound[i]))
            S.avail[i, t] = oh - rs
            S.onhand[i, t] = oh
        pol.after_day(t)
    S.n_orders = oid
    return S


def _fail_reason(payadd, u):
    if payadd > 0.05 and u < 0.8:
        return "gateway_error"
    return ["bank_declined", "upi_timeout", "insufficient_funds", "otp_failed", "gateway_error"][int(u * 5) % 5]


def _festive(d):
    from .world import festive_index
    return festive_index(d)


def _conv_by_day(W):
    """Average checkout conversion multiplier from the live site release, weighted by hour-of-day traffic."""
    hw = np.array(C.HOUR_W, dtype=float)
    hw /= hw.sum()
    out = np.ones(W["T"])
    for t in range(W["T"]):
        acc = 0.0
        for h in range(24):
            ts = day_ts(W["start"], t, h * 3600 + 1800)
            acc += hw[h] * W["release_at"](ts)[1]
        out[t] = acc
    return out


def _base_rates(W) -> np.ndarray:
    """Expected retail units/day per product at the start (used for opening stock and planning floors)."""
    prods = W["prods"]
    pop = np.array([p.pop for p in prods])
    total = 92.0 * W["scale"]
    return pop / pop.sum() * total * np.array([W["cat_season"][p.cat][0] for p in prods])


def _launch_receipt(S, i, t, rate):
    p = S.prods[i]
    qty = int(max(40, math.ceil(rate * 2.2 * 35)))
    split = _split(S, p, qty, None)
    po_id = len(S.pos) + 1
    sup = S.sup_cur[i]
    lead = C.SUP[sup][7]
    ord_t = t - lead - 2
    po = dict(id=po_id, p=i, sup=sup, qty=qty, split=split, cost=round(p.cost * C.SUP[sup][11], 2), ord_t=ord_t,
              promised_t=t, recv_t=t, cancelled=False, late=False, delay=0, launch=True, note="Launch stock (opening buy).")
    S.pos.append(po)
    for v, q in split:
        S.von[v] += q
    S.rcpt_mv.append((t, i, qty, f"PO-{po_id:04d}", po_id))
    return [v for v, _ in split]


def _split(S, p, qty, need):
    """Split a product-level quantity across its size variants (largest remainder)."""
    curve = np.array(p.curve, dtype=float)
    if need is not None:
        nd = np.maximum(np.array(need, dtype=float), 0)
        if nd.sum() > 0:
            curve = 0.5 * curve + 0.5 * nd / nd.sum()
    raw = curve / curve.sum() * qty
    base = np.floor(raw).astype(int)
    rem = qty - int(base.sum())
    order = np.argsort(-(raw - base), kind="stable")
    for j in order[:rem]:
        base[j] += 1
    return [(v, int(q)) for v, q in zip(p.vids, base) if q > 0]


def planner_rate(S, i, t):
    a = max(0, t - 28)
    n = t - a
    if n <= 0:
        return float(S.base_rate[i])
    r = float(S.units_retail[i, a:t].sum()) / n
    lt = S.launch_t[i]
    if t - lt < 14:
        r = max(r, float(S.base_rate[i]))
    return max(r, 0.15 * float(S.base_rate[i]), 0.12)


def _maybe_reorder(S, i, t, rng):
    p = S.prods[i]
    if not S.launched[i] or S.archived[i] is not None:
        return
    d = S.days[t]
    if i == S.hero and C.HERO_PLANNER_GAP[0] <= d <= C.HERO_PLANNER_GAP[1]:
        return
    sup = S.sup_cur[i]
    lead = C.SUP[sup][7]
    rate = planner_rate(S, i, t)
    rop = rate * (lead + 3.5 + S.safety[i])
    avail = sum(S.von[v] - S.vres[v] for v in p.vids)
    back = sum(S.vback_units[v] for v in p.vids)
    pos = avail + S.inbound[i] - back
    if pos >= rop:
        return
    cover = 10.0 * S.cover_mult[i]
    qty = int(max(20, math.ceil(rate * cover / 5.0) * 5)) + back
    need = [S.vback_units[v] + max(0.0, (rop + qty) * c - (S.von[v] - S.vres[v])) for v, c in zip(p.vids, p.curve)]
    split = _split(S, p, qty, need)
    u = rng.random(6)
    month = min(6, max(0, (d.year - 2026) * 12 + d.month - 5))
    pl = C.SUP[sup][9][month] * S.plate_mult[sup]
    late = bool(u[0] < pl)
    mean_d = C.SUP[sup][10]
    forced = i == S.hero and sup == 1 and C.HERO_LATE_WINDOW[0] <= d <= C.HERO_LATE_WINDOW[1]
    if forced:
        late, delay = True, 10 + int(u[1] * 5)
    elif late:
        delay = 1 + min(int(-math.log(max(1e-9, 1 - u[1])) * (mean_d - 1)), int(2.4 * mean_d))
    else:
        delay = -int(u[2] * 3)
    cancelled = bool(u[3] < 0.012) and not forced
    S.po_count[i] += 1
    po = dict(id=len(S.pos) + 1, p=i, sup=sup, qty=qty, split=split,
              cost=round(p.cost * C.SUP[sup][11] * (1 + (u[4] - 0.5) * 0.04), 2), ord_t=t, promised_t=t + lead,
              recv_t=t + max(3, lead + delay), cancelled=cancelled, late=late, delay=delay, launch=False, note=None, forced=forced)
    S.pos.append(po)
    if not cancelled:
        S.inbound[i] += qty
        if po["recv_t"] < S.T:
            S.arrivals[po["recv_t"]].append(po)


def _price_order(S, o, actp, covers, u):
    """Pick the single best applicable promotion and allocate its discount across lines (largest remainder, paise)."""
    gross_lines = [S.LPRICE[li] * S.LQ[li] for li in range(o.l0, o.l1)]
    gross = sum(gross_lines)
    best, best_k, best_alloc = 0, None, None
    for k in actp:
        pr = S.promos[k]
        elig = [j for j, li in enumerate(range(o.l0, o.l1)) if covers(pr, S.LP[li], o.wholesale)]
        if not elig:
            continue
        if pr["kind"] == "coupon":
            if not o.first or gross < 99900 or u > 0.72:
                continue
            total = min(int(round(gross * pr["pct"] / 100.0)), 30000)
            alloc = _alloc(total, [gross_lines[j] for j in range(len(gross_lines))])
        else:
            alloc = [0] * len(gross_lines)
            for j in elig:
                alloc[j] = int(round(gross_lines[j] * pr["pct"] / 100.0))
            total = sum(alloc)
        if total > best:
            best, best_k, best_alloc = total, k, alloc
    o.promo = best_k
    if best_alloc:
        for j, li in enumerate(range(o.l0, o.l1)):
            S.LDISC[li] = best_alloc[j]
    o.gross = gross
    o.disc = sum(S.LDISC[li] for li in range(o.l0, o.l1))
    o.net = o.gross - o.disc
    o.fee = 9900 if (o.net < 99900 and not o.wholesale) else 0


def _alloc(total, weights):
    s = sum(weights)
    if s <= 0:
        return [0] * len(weights)
    raw = [total * w / s for w in weights]
    base = [int(math.floor(x)) for x in raw]
    rem = total - sum(base)
    order = sorted(range(len(raw)), key=lambda j: (-(raw[j] - base[j]), j))
    for j in order[:rem]:
        base[j] += 1
    return base
