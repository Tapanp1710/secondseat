"""Management decisions taken inside the day loop.

Each decision is taken on a meeting day using ONLY information recorded before that day
(units ordered, snapshots, purchase-order receipts, deliveries, campaign spend). Its
effect is applied to the simulation from its effective date, so the outcome measured
later (narrative.py) is produced by the same transactions as everything else. Some true
effects are hidden random draws (price elasticity, promotion uplift, supplier response),
which is why some decisions succeed and others fail.
"""
from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict

import numpy as np

from . import config as C

D = C.D

# series key, title, department, weekday, hour, step days, attendees
SERIES = [
    ("wbr", "Weekly Business Review", "Management", 0, 10, 7, [1, 2, 3, 4, 5, 9, 15, 19, 28, 32, 42, 46]),
    ("inv", "Inventory Planning Meeting", "Inventory", 0, 15, 14, [28, 29, 30, 31, 33, 36]),
    ("proc", "Supplier & Procurement Review", "Procurement", 1, 11, 14, [32, 33, 34, 35, 28]),
    ("cs", "Support Quality Review", "Customer Support", 1, 15, 14, [19, 20, 21, 22, 34]),
    ("web", "Website & Checkout Review", "Website Operations", 1, 17, 14, [46, 47, 48, 49, 50, 10]),
    ("mkt", "Marketing Performance Sync", "Marketing", 2, 11, 14, [9, 10, 11, 12, 13, 14, 7]),
    ("wh", "Warehouse Operations Huddle", "Warehouse", 2, 17, 14, [36, 37, 40, 41, 42]),
    ("fin", "Finance & Margin Review", "Finance", 3, 16, 14, [5, 6, 7, 8, 3]),
    ("del", "Courier Performance Review", "Delivery", 3, 11, 14, [42, 43, 44, 45, 19]),
    ("sales", "Sales & Channels Review", "Sales", 4, 15, 14, [15, 16, 17, 18, 14]),
]
SERIES_BY_DEPT = {s[2]: s[0] for s in SERIES}


def meeting_calendar(start: dt.date, as_of: dt.date) -> list[dict]:
    out = []
    for key, title, dept, wd, hh, step, att in SERIES:
        d = start + dt.timedelta(days=(wd - start.weekday()) % 7)
        if key != "wbr":
            d += dt.timedelta(days=7 * (hash_key(key) % 2))
        while d <= as_of:
            out.append(dict(series=key, date=d, hour=hh, title=title, dept=dept, att=list(att)))
            d += dt.timedelta(days=step)
    # monthly leadership review: last Friday of each month
    d = D(start.year, start.month, 1)
    while d <= as_of:
        nm = D(d.year + (d.month == 12), d.month % 12 + 1, 1)
        last = nm - dt.timedelta(days=1)
        lf = last - dt.timedelta(days=(last.weekday() - 4) % 7)
        if start <= lf <= as_of:
            out.append(dict(series="mbr", date=lf, hour=17, title="Leadership Monthly Business Review", dept="Management",
                            att=[1, 2, 3, 4, 5, 9, 15, 19, 28, 32, 36, 42, 46]))
        d = nm
    out.sort(key=lambda m: (m["date"], m["hour"], m["title"]))
    return out


def hash_key(s: str) -> int:
    return sum(ord(c) * (i + 1) for i, c in enumerate(s))


# category, template, department series, count, first date, last date
TEMPLATES = [
    ("pricing", "price_up", "mkt", 9, D(2026, 5, 27), D(2026, 10, 21)),
    ("pricing", "price_down", "wbr", 9, D(2026, 6, 1), D(2026, 10, 26)),
    ("promotions", "promo", "mkt", 14, D(2026, 5, 20), D(2026, 10, 28)),
    ("inventory", "safety_up", "inv", 14, D(2026, 5, 18), D(2026, 11, 2)),
    ("inventory", "trim", "inv", 8, D(2026, 6, 1), D(2026, 10, 19)),
    ("supplier_selection", "sup_move", "proc", 8, D(2026, 5, 26), D(2026, 10, 20)),
    ("procurement", "sup_terms", "proc", 12, D(2026, 5, 19), D(2026, 11, 3)),
    ("marketing_allocation", "budget", "mkt", 20, D(2026, 5, 20), D(2026, 11, 4)),
    ("retention", "loyalty", "mkt", 4, D(2026, 6, 10), D(2026, 10, 14)),
    ("discontinuation", "discontinue", "wbr", 5, D(2026, 6, 15), D(2026, 10, 26)),
    ("delivery_partner", "zone_route", "del", 10, D(2026, 5, 21), D(2026, 11, 5)),
    ("returns_policy", "size_fix", "cs", 12, D(2026, 5, 26), D(2026, 11, 3)),
    ("website", "ux", "web", 4, D(2026, 6, 2), D(2026, 10, 13)),
    ("cost_control", "cost", "fin", 5, D(2026, 6, 4), D(2026, 10, 15)),
]

ZONES = ["local", "metro", "tier2", "remote"]
UNEVALUABLE = [
    (D(2026, 6, 9), "retention", "mkt", "Add a handwritten thank-you card to every parcel", 12, 13, 6,
     "No control group and no field in the records links a card to a repeat order."),
    (D(2026, 7, 7), "procurement", "proc", "Adopt a written onboarding SOP for new garment units", 32, 34, 35,
     "No new garment unit was onboarded after the SOP, so it was never exercised."),
    (D(2026, 8, 19), "marketing_allocation", "mkt", "Bring Instagram content scheduling in-house", 9, 13, 10,
     "Organic social performance is not captured in the records."),
    (D(2026, 9, 1), "hiring", "web", "Hire a second QA engineer", 46, 49, 5,
     "The hire had not joined by the review date; no measurable change attributable to it."),
    (D(2026, 9, 29), "cost_control", "fin", "Move the office broadband to an annual plan", 5, 8, 4,
     "The saving is below the month-to-month noise in utilities spend."),
    (D(2026, 7, 28), "returns_policy", "cs", "Offer store credit instead of refunds on request", 19, 20, 6,
     "Store credit is not recorded as a distinct payment type, so uptake cannot be measured."),
]


class Policies:
    def __init__(self, S):
        self.S = S
        self.rng = S.rng_pol
        W = S.W
        self.cal = meeting_calendar(W["start"], W["as_of"])
        self.by_series = defaultdict(list)
        for m in self.cal:
            self.by_series[m["series"]].append(m["date"])
        self.due = defaultdict(list)
        for cat, tmpl, ser, n, d0, d1 in TEMPLATES:
            dates = self.by_series.get(ser, [])
            cand = [d for d in dates if d0 <= d <= d1 and W["start"] < d <= W["as_of"]]
            if not cand:
                continue
            picks = sorted(cand[min(len(cand) - 1, int(round(k * (len(cand) - 1) / max(1, n - 1))))] for k in range(n))
            for d in picks:
                self.due[d].append((cat, tmpl, ser))
        self.reversal_checks = defaultdict(list)
        self.last_on = {}                         # entity key -> decision key (for supersession)
        self.zone_route = {}
        S.zone_route = self.zone_route
        self.pack_damage_from = None
        S.pack_damage = lambda t: self.pack_damage_from is not None and t >= self.pack_damage_from
        S.pay_fail_mult = 1.0
        self.wh_plan = self._wholesale_plan()
        self.ndec = 0

    # ───────────────────────── helpers (data strictly before day t) ─────────────────────────
    def ti(self, d):
        return (d - self.S.start).days

    def dt_(self, t):
        return self.S.days[min(max(t, 0), self.S.T - 1)]

    def units(self, i, a, b):
        a = max(0, a)
        return float(self.S.units_retail[i, a:b].sum()) if b > a else 0.0

    def rate(self, i, t, n=28):
        a = max(self.S.launch_t[i], t - n)
        return self.units(i, a, t) / max(1, t - a)

    def cover(self, i, t):
        return float(self.S.avail[i, t - 1]) / max(self.rate(i, t), 0.15) if t > 0 else 99.0

    def so_days(self, i, a, b):
        a = max(a, self.S.launch_t[i])
        return int((self.S.avail[i, a:b] <= 0).sum()) if b > a else 0

    def ontime(self, t, a, sup=None, prod=None):
        n = ok = 0
        for po in self.S.pos:
            if po["cancelled"] or po["launch"] or po["promised_t"] >= t or po["promised_t"] < a:
                continue
            if sup is not None and po["sup"] != sup:
                continue
            if prod is not None and po["p"] != prod:
                continue
            n += 1
            ok += int(po["recv_t"] <= po["promised_t"] and po["recv_t"] < t)
        return n, ok

    def carrier_late(self, t, a, zone=None):
        st = defaultdict(lambda: [0, 0])
        for (ft, car, late, fails, cust, oid) in self.S.deliv:
            if a <= ft < t and (zone is None or self.S.cust[cust]["zone"] == zone):
                st[car][0] += 1
                st[car][1] += int(late > 0)
        return st

    def family_roas(self, fam, a, b):
        S = self.S
        spend = sum(x[2] for x in S.camp_daily if a <= x[1] < b and S.camps[x[0]]["family"] == fam)
        rev = 0.0
        for o in S.orders:
            if o.t < a:
                continue
            if o.t >= b:
                break
            if o.camp is not None and S.camps[o.camp]["family"] == fam and o.status != "cancelled":
                rev += o.net / 100.0
        return spend, rev

    def add(self, t, cat, tmpl, ser, title, entity, params, metric, **kw):
        S = self.S
        self.ndec += 1
        key = f"D{self.ndec:03d}"
        ent_key = (entity.get("type"), entity.get("id")) if entity else None
        rec = dict(key=key, cat=cat, tmpl=tmpl, t=t, date=self.dt_(t), series=ser, title=title, entity=entity, params=params,
                   metric=metric, superseded_by=None, reverses=kw.pop("reverses", None), reversed_by=None, **kw)
        if ent_key and ent_key[0] in ("product", "category", "supplier", "family", "zone") and metric:
            prev = self.last_on.get(ent_key)
            if prev is not None:
                pr = next(x for x in S.decisions if x["key"] == prev)
                if pr["metric"] and t < pr["t"] + pr["metric"].get("lag", 0) + pr["metric"].get("win", 28) and rec["reverses"] != prev \
                        and pr["reversed_by"] is None:
                    pr["superseded_by"] = key
            self.last_on[ent_key] = key
        if rec["reverses"]:
            pr = next(x for x in S.decisions if x["key"] == rec["reverses"])
            pr["reversed_by"] = key
        S.decisions.append(rec)
        return rec

    # ───────────────────────── daily hooks ─────────────────────────
    def before_day(self, t):
        S = self.S
        d = S.days[t]
        self._scripted(t, d)
        for (cat, tmpl, ser) in self.due.get(d, []):
            getattr(self, "t_" + tmpl)(t, cat, ser)
        for rk in self.reversal_checks.pop(t, []):
            self._check_reversal(t, rk)

    def after_day(self, t):
        S = self.S
        d = S.days[t]
        if d == C.HV_CHURN[0]:
            cands = [(S.cust_spend[i], i) for i in range(len(S.cust)) if not S.cust[i]["wholesale"] and S.cust_orders[i] >= 3]
            cands.sort(key=lambda x: (-x[0], x[1]))
            top = [i for _, i in cands[:max(5, int(round(48 * S.W["scale"])))]]
            span = (C.HV_CHURN[1] - C.HV_CHURN[0]).days
            for i in top:
                k = t + 1 + int(self.rng.integers(0, span))
                S.lam_sched[k].append((i, 0.02))
            S.hv_churned = top

    # ───────────────────────── scripted chain decisions ─────────────────────────
    def _scripted(self, t, d):
        S = self.S
        hero, hp = S.prods[S.hero], S.hero
        if d == D(2026, 6, 4):
            self.add(t, "expansion", "wholesale", "sales", "Open boutique wholesale programme to two more accounts",
                     {"type": "channel", "id": "wholesale", "name": "Wholesale"}, {}, dict(kind="channel_rev", chan="wholesale", lag=0, win=56,
                     target=0.25, dir=1), owner=15, rec=17, opp=[6], scripted=True)
        if d == D(2026, 6, 20):
            self.pack_damage_from = self.ti(D(2026, 7, 1))
            self.add(t, "cost_control", "packaging", "fin", "Switch mailers to GreenPack Solutions compostable bags",
                     {"type": "supplier", "id": 29, "name": C.SUP[29][2]}, {"from": D(2026, 7, 1), "saving": 0.12},
                     dict(kind="pack_cost", lag=11, win=42, target=-0.10, dir=-1), owner=6, rec=36, opp=[19], scripted=True)
        if d == D(2026, 7, 9):
            self.add(t, "cost_control", "software", "fin", "Consolidate helpdesk and email tools into one suite",
                     {"type": "expense", "id": "software", "name": "Software"}, {"from": D(2026, 8, 1), "saving": 0.18},
                     dict(kind="expense_cat", cat="software", lag=23, win=60, target=-0.15, dir=-1), owner=5, rec=7, opp=[19], scripted=True)
        if d == D(2026, 7, 14):
            self.add(t, "expansion", "marketplace_b", "sales", "List the catalogue on Marketplace B from 1 August",
                     {"type": "channel", "id": "marketplace", "name": "Marketplace B"}, {"from": D(2026, 8, 1)},
                     dict(kind="campaign_family_orders", fam="MP-ADS-B", lag=18, win=56, target=150, dir=1), owner=15, rec=16, opp=[5], scripted=True)
        if d == D(2026, 7, 15):
            self.add(t, "inventory", "hero_expedite", "inv", f"Expedite the open {hero.sku} PO with {C.SUP[1][2]}; keep the creator campaign live",
                     {"type": "product", "id": hero.id, "name": hero.name}, {}, dict(kind="hero_po", lag=0, win=21, target=0, dir=-1),
                     owner=28, rec=29, opp=[11], scripted=True, war_room="hero")
        if d == D(2026, 8, 12):
            for i in (hp, S.pidx[C.HERO2_SKU]):
                S.sup_cur[i] = 2
            self.add(t, "supplier_selection", "hero_switch", "proc", f"Move the Indigo Ikat bestsellers from {C.SUP[1][2]} to {C.SUP[2][2]} (+9% unit cost, 9-day lead)",
                     {"type": "product", "id": hero.id, "name": hero.name}, {"from": 1, "to": 2},
                     dict(kind="hero_switch", lag=0, win=70, target=0.85, dir=1), owner=32, rec=33, opp=[6], scripted=True)
        if d == D(2026, 8, 28):
            pid = S.promos.index(next(p for p in S.promos if p["code"] == "LINEN15"))
            S.promos[pid]["dec"] = "linen"
            self.add(t, "promotions", "linen", "wbr", "Approve 15% (not 25%) on Linen Shirts for 1-14 September",
                     {"type": "category", "id": "Linen Shirts", "name": "Linen Shirts"}, {"promo": pid},
                     dict(kind="linen", lag=4, win=14, target=0.30, dir=1), owner=1, rec=10, opp=[6], scripted=True, war_room="linen")
        if d == D(2026, 9, 3):
            if S.qbatch_t is not None:
                S.quarantine_t = t
            q = S.prods[S.qsku]
            self.add(t, "procurement", "quality", "proc", f"Quarantine the XL batch of {q.sku}, charge back {C.SUP[q.sup][2]} and add pre-dispatch fit QC",
                     {"type": "product", "id": q.id, "name": q.name}, {"supplier": q.sup},
                     dict(kind="xl_returns", lag=0, win=50, target=0.10, dir=-1), owner=34, rec=40, opp=[30], scripted=True, war_room="quality")
            self.add(t, "website", "release_bad", "web", "Ship the one-page checkout redesign (release r2026.09.08)",
                     {"type": "release", "id": "r2026.09.08", "name": "r2026.09.08"}, {}, dict(kind="checkout", rel="r2026.09.08", lag=5, win=9,
                     target=0.03, dir=1), owner=46, rec=47, opp=[49], scripted=True)
        if d == D(2026, 9, 14):
            self.add(t, "hiring", "support_hire", "cs", "Hire two festive-season contract support agents",
                     {"type": "department", "id": "Customer Support", "name": "Customer Support"}, {},
                     dict(kind="first_response", lag=21, win=28, target=-0.25, dir=-1), owner=19, rec=20, opp=[6], scripted=True)
        if d == D(2026, 9, 17):
            bad = next(x for x in S.decisions if x["tmpl"] == "release_bad")
            self.add(t, "website", "rollback", "web", "Roll back release r2026.09.08 to the previous checkout",
                     {"type": "release", "id": "r2026.09.08", "name": "r2026.09.08"}, {}, dict(kind="checkout", rel="r2026.09.17-rollback", lag=1,
                     win=14, target=0.10, dir=1, base_rel="r2026.09.08"), owner=46, rec=48, opp=[50], scripted=True, reverses=bad["key"],
                     war_room="release")
        if d == D(2026, 9, 10):
            for i, p in enumerate(S.prods):
                if p.cat == "Kurtas":
                    S.cover_mult[i] *= 1.5
                    S.safety[i] += 3
            self.add(t, "inventory", "festive_build", "inv", "Pre-build festive kurta stock: 1.5x cover and +3 days safety stock",
                     {"type": "category", "id": "Kurtas", "name": "Kurtas"}, {}, dict(kind="cat_stockout", cat="Kurtas", lag=21, win=35,
                     target=0.5, dir=-1), owner=28, rec=31, opp=[6], scripted=True)
        if d == D(2026, 9, 21):
            w = S.carrier_w
            names = [c[0] for c in C.CARRIERS]
            ek = names.index(C.DEGRADED_CARRIER)
            self._pending_carrier = (self.ti(C.COURIER_SHIFT), ek)
            self.add(t, "delivery_partner", "ekart_shift", "del", f"Shift most {C.DEGRADED_CARRIER} volume to Delhivery and Blue Dart from 24 September",
                     {"type": "carrier", "id": C.DEGRADED_CARRIER, "name": C.DEGRADED_CARRIER}, {"from": C.COURIER_SHIFT},
                     dict(kind="late_rate", lag=3, win=28, target=-0.30, dir=-1), owner=42, rec=43, opp=[6], scripted=True, war_room="courier")
        if getattr(self, "_pending_carrier", None) and self._pending_carrier[0] == t:
            ek = self._pending_carrier[1]
            S.carrier_w[ek] = 0.07
            S.carrier_w[0] += 0.13
            S.carrier_w[1] += 0.10
            self._pending_carrier = None
        if d == D(2026, 9, 24):
            self._cap_from = self.ti(D(2026, 10, 3))
            self.add(t, "hiring", "packers", "wh", "Hire eight temporary packers for the festive peak (from 3 October)",
                     {"type": "department", "id": "Warehouse", "name": "Warehouse"}, {}, dict(kind="dispatch_lag", lag=9, win=28, target=1.2, dir=-1),
                     owner=36, rec=37, opp=[6], scripted=True)
        if getattr(self, "_cap_from", None) == t:
            S.cap_add += 40
        if d == D(2026, 10, 1):
            self.add(t, "hiring", "analyst", "fin", "Hire a marketing analytics analyst",
                     {"type": "department", "id": "Marketing", "name": "Marketing"}, {}, dict(kind="none", lag=0, win=0, target=0, dir=0),
                     owner=9, rec=10, opp=[5], scripted=True, unevaluable="No operational metric in the records isolates the effect of one analyst hire.")
        if d == D(2026, 10, 7):
            for f, m in (("PS-SHIRTS", 0.7), ("PS-KURTAS", 0.8), ("IG-PROSP", 1.25)):
                S.fam_mult[f] *= m
            self.add(t, "marketing_allocation", "search_cut", "mkt", "Cut generic search budgets (shirts -30%, kurtas -20%) and move spend to Instagram prospecting",
                     {"type": "family", "id": "PS-SHIRTS", "name": "Search: handloom shirts (generic)"}, {},
                     dict(kind="family_cac", fam="PS-SHIRTS", lag=1, win=28, target=-0.15, dir=-1), owner=9, rec=10, opp=[11], scripted=True)
        if d == D(2026, 10, 5):
            cands = [i for i, p in enumerate(S.prods) if p.cat == "Printed Shirts" and S.archived[i] is None and S.launched[i]]
            cands.sort(key=lambda i: (self.units(i, t - 56, t), i))
            for i in cands[:3]:
                self._archive(i, t)
            names = ", ".join(S.prods[i].sku for i in cands[:3])
            self.add(t, "discontinuation", "printed_exit", "wbr", f"Discontinue three slow printed shirts ({names}) and clear at 30% off",
                     {"type": "products", "id": [S.prods[i].id for i in cands[:3]], "name": names}, {"pids": cands[:3]},
                     dict(kind="clearance", pids=cands[:3], lag=0, win=35, target=0.5, dir=1), owner=1, rec=31, opp=[13], scripted=True)
        if d == D(2026, 10, 21):
            self.add(t, "retention", "winback", "mkt", "Email win-back offer for lapsed gold and platinum customers",
                     {"type": "campaign", "id": "EM-WINBACK-LAPSED", "name": "EM-WINBACK-LAPSED"}, {},
                     dict(kind="campaign_orders", code="EM-WINBACK-LAPSED", lag=7, win=28, target=20, dir=1), owner=12, rec=12, opp=[5], scripted=True)
        if d == D(2026, 8, 31):
            self.add(t, "retention", "reengage", "mkt", "WhatsApp re-engagement for customers lapsed 90+ days",
                     {"type": "campaign", "id": "WA-REENGAGE-90D", "name": "WA-REENGAGE-90D"}, {},
                     dict(kind="campaign_orders", code="WA-REENGAGE-90D", lag=8, win=21, target=25, dir=1), owner=12, rec=12, opp=[7], scripted=True)
        for sku, ld in C.LAUNCHES.items():
            if d == ld - dt.timedelta(days=21):
                i = S.pidx[sku]
                p = S.prods[i]
                self.add(t, "product_launch", "launch", "wbr", f"Launch {p.name} ({p.sku}) on {ld:%d %b}",
                         {"type": "product", "id": p.id, "name": p.name}, {"launch": ld},
                         dict(kind="sellthrough", pid=i, lag=21, win=28, target=0.35, dir=1), owner=9, rec=13, opp=[6], scripted=True)
        for tag, ts, conv, payadd in C.RELEASES:
            if tag in ("r2026.09.08", "r2026.09.17-rollback"):
                continue
            if d == ts.date() - dt.timedelta(days=4) and ts.date() <= self.S.W["as_of"]:
                self.add(t, "website", "release", "web", f"Approve release {tag} for production",
                         {"type": "release", "id": tag, "name": tag}, {"rel": tag},
                         dict(kind="checkout", rel=tag, lag=4, win=14, target=0.0, dir=1), owner=46, rec=49, opp=[48], scripted=True)
        for (dd, cat, ser, title, owner, rec_, opp_, why) in UNEVALUABLE:
            if d == dd:
                self.add(t, cat, "soft", ser, title, {"type": "department", "id": C.EMP[owner][3], "name": C.EMP[owner][3]}, {},
                         dict(kind="none", lag=0, win=0, target=0, dir=0), owner=owner, rec=rec_, opp=[opp_], scripted=True, unevaluable=why)
        if d == D(2026, 10, 12):
            self.add(t, "website", "ux_app", "web", "Make the app the default for festive push traffic (deep links to app)",
                     {"type": "channel", "id": "app", "name": "App"}, {}, dict(kind="none", lag=0, win=0, target=0, dir=0),
                     owner=46, rec=50, opp=[10], scripted=True, obsolete="Superseded before measurement: push links were routed back to web when the 26 Oct release changed deep-link handling.")

    def _archive(self, i, t):
        S = self.S
        S.archived[i] = t
        newp = float(max(399, int(S.price[i] * 0.7) // 10 * 10 - 1))
        S.price[i] = newp
        S.price_hist[i].append((t, newp))

    # ───────────────────────── templated decisions ─────────────────────────
    def busy(self, typ, id_, t):
        k = self.last_on.get((typ, id_))
        if k is None:
            return False
        dec = next(x for x in self.S.decisions if x["key"] == k)
        mt = dec["metric"] or {}
        return t < dec["t"] + mt.get("lag", 0) + mt.get("win", 28)

    def _eligible(self, t, min_age=60, free=True):
        S = self.S
        return [i for i in range(S.P) if S.launched[i] and S.archived[i] is None and t - S.launch_t[i] >= min_age
                and not (free and self.busy("product", S.prods[i].id, t))]

    def t_price_up(self, t, cat, ser):
        S = self.S
        el = [i for i in self._eligible(t) if S.prods[i].cat != "Linen Shirts" and i != S.hero
              and all(t - x[0] > 45 for x in S.price_hist[i][1:])]
        el.sort(key=lambda i: (-self.units(i, t - 28, t), i))
        top = el[:10]
        if not top:
            return
        i = top[int(self.rng.integers(len(top)))]
        old = S.price[i]
        new = old + (100 if old >= 900 else 50)
        S.price[i] = new
        S.price_hist[i].append((t, new))
        p = S.prods[i]
        rec = self.add(t, cat, "price_up", ser, f"Raise the price of {p.name} ({p.sku}) from INR {old:,.0f} to INR {new:,.0f}",
                       {"type": "product", "id": p.id, "name": p.name}, {"old": old, "new": new, "pid": i},
                       dict(kind="product_gp", pid=i, lag=1, win=28, target=0.06, dir=1), owner=9, rec=10, opp=[12])
        self.reversal_checks[t + 22].append(rec["key"])

    def t_price_down(self, t, cat, ser):
        S = self.S
        el = [i for i in self._eligible(t) if S.prods[i].cat != "Linen Shirts" and all(t - x[0] > 45 for x in S.price_hist[i][1:])]
        el.sort(key=lambda i: (-self.cover(i, t), i))
        top = el[:6]
        if not top:
            return
        i = top[int(self.rng.integers(len(top)))]
        old = S.price[i]
        new = max(599.0, old - 100)
        if new >= old:
            new = old - 50
        S.price[i] = new
        S.price_hist[i].append((t, new))
        p = S.prods[i]
        self.add(t, cat, "price_down", ser, f"Cut the price of {p.name} ({p.sku}) from INR {old:,.0f} to INR {new:,.0f} to move stock",
                 {"type": "product", "id": p.id, "name": p.name}, {"old": old, "new": new, "pid": i, "cover": self.cover(i, t)},
                 dict(kind="product_units", pid=i, lag=1, win=28, target=0.20, dir=1), owner=1, rec=31, opp=[6])

    def _check_reversal(self, t, key):
        S = self.S
        rec = next(x for x in S.decisions if x["key"] == key)
        if rec["superseded_by"] or rec["reversed_by"]:
            return
        if rec["tmpl"] == "budget":
            f = rec["params"]["fam"]
            sp, rv = self.family_roas(f, rec["t"] + 1, t)
            if sp > 0 and rv / sp < 1.4:
                S.fam_mult[f] /= 1.3
                self.add(t, "marketing_allocation", "budget_revert", "mkt", f"Reverse the budget increase on {rec['entity']['name']}",
                         rec["entity"], {"fam": f, "roas": rv / sp, "spend": sp, "rev": rv, "up": False},
                         dict(kind="family_rev_per_spend", fam=f, lag=1, win=21, target=0.10, dir=1), owner=9, rec=7, opp=[10], reverses=key)
            return
        if rec["tmpl"] == "zone_route":
            z = rec["params"]["zone"]
            st = self.carrier_late(t, rec["t"] + 2, zone=z)
            n = sum(v[0] for v in st.values())
            if n >= 10 and sum(v[1] for v in st.values()) / n > rec["params"]["rate"]:
                self.zone_route.pop(z, None)
                self.add(t, "delivery_partner", "zone_revert", "del", f"Undo the {z} routing change; late rate did not improve",
                         rec["entity"], {"zone": z, "rate": sum(v[1] for v in st.values()) / n, "n": n, "carrier": rec["params"]["carrier"],
                                         "crate": rec["params"]["crate"]},
                         dict(kind="zone_late", zone=z, lag=2, win=28, target=-0.10, dir=-1), owner=42, rec=44, opp=[43], reverses=key)
            return
        i = rec["params"]["pid"]
        a0, a1 = rec["t"] - 28, rec["t"]
        b0, b1 = rec["t"] + 1, t
        tot_b = float(S.units_retail[:, max(0, a0):a1].sum()) / max(1, a1 - max(0, a0))
        tot_a = float(S.units_retail[:, b0:b1].sum()) / max(1, b1 - b0)
        ub = self.units(i, a0, a1) / max(1, a1 - max(0, a0)) / max(tot_b, 1e-9)
        ua = self.units(i, b0, b1) / max(1, b1 - b0) / max(tot_a, 1e-9)
        if ub > 0 and ua < 0.9 * ub:
            old = rec["params"]["old"]
            S.price[i] = old
            S.price_hist[i].append((t, old))
            p = S.prods[i]
            self.add(t, "pricing", "price_revert", "mkt", f"Revert the price of {p.name} ({p.sku}) to INR {old:,.0f}",
                     {"type": "product", "id": p.id, "name": p.name}, {"old": rec["params"]["new"], "new": old, "pid": i,
                     "drop": 1 - ua / ub}, dict(kind="product_units", pid=i, lag=1, win=28, target=0.15, dir=1), owner=9, rec=7, opp=[10],
                     reverses=key)

    def t_promo(self, t, cat, ser):
        S = self.S
        cats = sorted({p.cat for p in S.prods})
        d0 = self.dt_(t + 3)
        busy = {p["scope"] for p in S.promos if p["kind"] == "promo" and p["end"] >= d0 - dt.timedelta(days=7) and p["start"] <= d0 + dt.timedelta(days=21)}
        scores = []
        for c in cats:
            if c in busy or c == "Linen Shirts" or self.busy("category", c, t):
                continue
            idx = [i for i, p in enumerate(S.prods) if p.cat == c and S.launched[i]]
            u14 = sum(self.units(i, t - 14, t) for i in idx)
            u28 = sum(self.units(i, t - 28, t - 14) for i in idx)
            cov = sum(float(S.avail[i, t - 1]) for i in idx) / max(1.0, u14 / 14)
            scores.append((-(cov / 30.0) + (u14 / max(u28, 1.0)), c, cov, u14, u28))
        if not scores:
            return
        scores.sort()
        _, c, cov, u14, u28 = scores[0]
        pct = [10, 12, 15, 20][int(self.rng.integers(4))]
        dur = 5 + int(self.rng.integers(0, 5))
        up = float(self.rng.uniform(0.95, 1.65))
        start = self.dt_(t + 3)
        end = start + dt.timedelta(days=dur - 1)
        code = "".join(w[0] for w in c.split()).upper() + f"{pct}-{start:%m%d}"
        S.promos.append(dict(code=code, name=f"{c} {pct}% offer", start=start, end=end, pct=pct, scope=c, up=up, owner=10,
                             why=f"{c}: {cov:.0f} days of cover at the current sales rate; units {u14:.0f} in the last 14 days vs {u28:.0f} in the 14 before.",
                             kind="promo", dec=None))
        k = len(S.promos) - 1
        rec = self.add(t, cat, "promo", ser, f"Run {pct}% off {c} from {start:%d %b} to {end:%d %b}",
                       {"type": "category", "id": c, "name": c}, {"promo": k, "cover": cov, "u14": u14, "u28": u28},
                       dict(kind="promo", promo=k, lag=3, win=dur, target=0.30, dir=1), owner=9, rec=10, opp=[6])
        S.promos[k]["dec"] = rec["key"]

    def t_safety_up(self, t, cat, ser):
        S = self.S
        el = [i for i in self._eligible(t, 30) if S.prods[i].cat != "Linen Shirts"]
        el.sort(key=lambda i: (-self.so_days(i, t - 28, t), self.cover(i, t), i))
        if not el:
            return
        i = el[int(self.rng.integers(min(3, len(el))))]
        S.cover_mult[i] *= 1.35
        S.safety[i] += 3
        p = S.prods[i]
        self.add(t, cat, "safety_up", ser, f"Raise safety stock and reorder quantity for {p.name} ({p.sku})",
                 {"type": "product", "id": p.id, "name": p.name}, {"pid": i, "so28": self.so_days(i, t - 28, t), "cover": self.cover(i, t)},
                 dict(kind="stockout_days", pid=i, lag=7, win=42, target=0.5, dir=-1), owner=28, rec=29, opp=[6])

    def t_trim(self, t, cat, ser):
        S = self.S
        el = [i for i in self._eligible(t) if S.prods[i].cat != "Linen Shirts" and i != S.hero]
        el.sort(key=lambda i: (-self.cover(i, t), i))
        if not el:
            return
        i = el[int(self.rng.integers(min(4, len(el))))]
        S.cover_mult[i] *= 0.7
        p = S.prods[i]
        self.add(t, cat, "trim", ser, f"Cut the reorder quantity for {p.name} ({p.sku}) by 30%",
                 {"type": "product", "id": p.id, "name": p.name}, {"pid": i, "cover": self.cover(i, t)},
                 dict(kind="onhand", pid=i, lag=14, win=42, target=-0.20, dir=-1), owner=28, rec=31, opp=[15])

    def t_sup_move(self, t, cat, ser):
        S = self.S
        best = None
        for i in self._eligible(t, 30):
            s = S.sup_cur[i]
            if s not in C.ALTERNATES or i in (S.hero, S.pidx[C.HERO2_SKU]):
                continue
            n, ok = self.ontime(t, t - 90, sup=s)
            if n < 4:
                continue
            sc = (ok / n, -self.units(i, t - 28, t), i)
            if best is None or sc < best[0]:
                best = (sc, i, s, n, ok)
        if best is None:
            return
        _, i, s, n, ok = best
        alts = C.ALTERNATES[s]
        new = alts[int(self.rng.integers(len(alts)))]
        S.sup_cur[i] = new
        p = S.prods[i]
        self.add(t, cat, "sup_move", ser, f"Move {p.name} ({p.sku}) from {C.SUP[s][2]} to {C.SUP[new][2]}",
                 {"type": "product", "id": p.id, "name": p.name}, {"pid": i, "from": s, "to": new, "n": n, "ok": ok},
                 dict(kind="po_ontime_product", pid=i, sup=new, lag=0, win=63, target=0.85, dir=1), owner=32, rec=33, opp=[34])

    def t_sup_terms(self, t, cat, ser):
        S = self.S
        best = None
        for s in C.GARMENT_SUPPLIERS:
            if self.busy("supplier", s, t):
                continue
            n, ok = self.ontime(t, t - 90, sup=s)
            if n < 4:
                continue
            sc = (ok / n, s)
            if best is None or sc < best[0]:
                best = (sc, s, n, ok)
        if best is None:
            return
        _, s, n, ok = best
        resp = float(self.rng.uniform(0.40, 1.30))
        S.plate_mult[s] *= resp
        terms = ["a 10% production advance and a weekly production call", "a penalty clause of 1% per late day",
                 "split POs into two smaller lots", "fabric pre-booking with the weaving cluster"][int(self.rng.integers(4))]
        self.add(t, cat, "sup_terms", ser, f"Agree {terms} with {C.SUP[s][2]}",
                 {"type": "supplier", "id": s, "name": C.SUP[s][2]}, {"sup": s, "n": n, "ok": ok, "terms": terms},
                 dict(kind="po_ontime_supplier", sup=s, lag=7, win=56, target=0.20, dir=1), owner=32, rec=35, opp=[6])

    def t_budget(self, t, cat, ser):
        S = self.S
        fams = sorted({c["family"] for c in S.camps if c["start"] <= self.dt_(t) <= c["end"] and c["code"] != c["family"]})
        stats = []
        for f in fams:
            if self.busy("family", f, t):
                continue
            sp, rv = self.family_roas(f, t - 28, t)
            if sp < 5000 * S.W["scale"]:
                continue
            stats.append((rv / sp if sp else 0.0, f, sp, rv))
        if not stats:
            return
        stats.sort()
        up = self.ndec % 2 == 0
        roas, f, sp, rv = stats[-1] if up else stats[0]
        if up and roas < 1.8:
            up = False
            roas, f, sp, rv = stats[0]
        mult = 1.3 if up else 0.7
        S.fam_mult[f] *= mult
        name = next(c["name"] for c in S.camps if c["family"] == f).split(" - ")[0]
        rec = self.add(t, cat, "budget", ser, f"{'Increase' if up else 'Cut'} the {name} budget by 30%",
                 {"type": "family", "id": f, "name": name}, {"fam": f, "roas": roas, "spend": sp, "rev": rv, "up": up},
                 dict(kind="family_roas" if up else "family_rev_per_spend", fam=f, lag=1, win=21, target=(1.8 if up else 0.15), dir=1),
                 owner=9, rec=10 if f.startswith(("PS", "RT")) else 11, opp=[7])
        if up:
            self.reversal_checks[t + 15].append(rec["key"])

    def t_loyalty(self, t, cat, ser):
        S = self.S
        kind = ["perk", "care"][sum(1 for x in S.decisions if x["tmpl"] == "loyalty") % 2]
        eff = float(self.rng.uniform(0.92, 1.35))
        if kind == "perk":
            spend = defaultdict(float)
            for o in S.orders:
                if o.t >= t - 28:
                    break
                if o.status != "cancelled":
                    spend[o.cust] += o.net / 100.0
            idx = sorted(i for i, v in spend.items() if v >= 5000 and not S.cust[i]["wholesale"])
            for i in idx:
                S.lam[i] *= eff
            self.add(t, cat, "loyalty", ser, "Free express shipping and early access for gold and platinum customers",
                     {"type": "segment", "id": "gold_platinum", "name": "Gold/platinum customers"}, {"cohort": idx, "kind": kind},
                     dict(kind="cohort_orders", cohort=idx, lag=1, win=28, target=0.10, dir=1), owner=12, rec=12, opp=[5])
        else:
            S.newcust_mult = (t, eff)
            self.add(t, cat, "loyalty", ser, "WhatsApp care-and-styling series for every new first-time buyer",
                     {"type": "segment", "id": "first_time", "name": "First-time buyers"}, {"kind": kind},
                     dict(kind="new_repeat", lag=0, win=30, target=0.10, dir=1), owner=12, rec=13, opp=[7])

    def t_discontinue(self, t, cat, ser):
        S = self.S
        el = [i for i in self._eligible(t, 120, free=False) if S.prods[i].cat not in ("Linen Shirts",) and i not in (S.hero, S.qsku)]
        el.sort(key=lambda i: (self.units(i, t - 56, t), i))
        if not el:
            return
        i = el[0]
        old = S.price[i]
        self._archive(i, t)
        p = S.prods[i]
        self.add(t, cat, "discontinue", ser, f"Discontinue {p.name} ({p.sku}) and clear remaining stock at 30% off",
                 {"type": "product", "id": p.id, "name": p.name}, {"pids": [i], "old": old, "u56": self.units(i, t - 56, t)},
                 dict(kind="clearance", pids=[i], lag=0, win=35, target=0.6, dir=1), owner=1, rec=31, opp=[13])

    def t_zone_route(self, t, cat, ser):
        S = self.S
        best = None
        for z in ZONES:
            if self.busy("zone", z, t):
                continue
            st = self.carrier_late(t, t - 28, zone=z)
            n = sum(v[0] for v in st.values())
            if n < 25 * S.W["scale"] + 5:
                continue
            rate = sum(v[1] for v in st.values()) / n
            good = sorted(((v[1] / v[0], c) for c, v in st.items() if v[0] >= 8), key=lambda x: (x[0], x[1]))
            if not good:
                continue
            if best is None or rate > best[0]:
                best = (rate, z, n, good[0][1], good[0][0])
        if best is None:
            return
        rate, z, n, car, crate = best
        self.zone_route[z] = (car, 0.6)
        rec = self.add(t, cat, "zone_route", ser, f"Route 60% of {z} parcels to {car}",
                 {"type": "zone", "id": z, "name": f"{z} zone"}, {"zone": z, "carrier": car, "rate": rate, "n": n, "crate": crate},
                 dict(kind="zone_late", zone=z, lag=2, win=28, target=-0.25, dir=-1), owner=42, rec=43, opp=[44])
        self.reversal_checks[t + 16].append(rec["key"])

    def t_size_fix(self, t, cat, ser):
        S = self.S
        cnt = defaultdict(lambda: [0, 0])
        for r in S.return_specs:
            if r["req_t"] < t and r["req_t"] >= t - 56 and r["reason"] == "size_issue" and not r["defect"]:
                cnt[S.LP[r["li"]]][0] += 1
        for (ft, car, late, fails, cust, oid) in S.deliv:
            if t - 60 <= ft < t - 4:
                o = S.orders[oid - 1]
                for li in range(o.l0, o.l1):
                    cnt[S.LP[li]][1] += 1
        done = {x["params"].get("pid") for x in S.decisions if x["tmpl"] == "size_fix"}
        el = sorted(((v[0] / max(v[1], 1), i, v[0], v[1]) for i, v in cnt.items() if v[1] >= 12 and i not in done and i != S.qsku and not self.busy("product", S.prods[i].id, t)),
                    key=lambda x: (-x[0], x[1]))
        if not el:
            return
        rate, i, nr, nd = el[0]
        eff = float(self.rng.uniform(0.30, 1.10))
        S.size_fix[i] *= eff
        p = S.prods[i]
        self.add(t, cat, "size_fix", ser, f"Re-measure and republish the size chart for {p.name} ({p.sku}); add fit notes",
                 {"type": "product", "id": p.id, "name": p.name}, {"pid": i, "rate": rate, "nr": nr, "nd": nd},
                 dict(kind="size_returns", pid=i, lag=5, win=49, target=-0.45, dir=-1), owner=19, rec=21 if i % 2 else 34, opp=[15])

    def t_ux(self, t, cat, ser):
        S = self.S
        k = sum(1 for x in S.decisions if x["tmpl"] == "ux")
        opts = [("Add a size-guide prompt on product pages", "size_all"), ("Enable UPI intent and saved cards at checkout", "payfail"),
                ("Show delivery-date estimates on product pages", "none"), ("Add COD order confirmation by WhatsApp", "codconf")]
        title, kind = opts[k % len(opts)]
        eff = float(self.rng.uniform(0.75, 1.08))
        unev = None
        if kind == "size_all":
            for i in range(S.P):
                S.size_fix[i] *= eff
            metric = dict(kind="size_returns_all", lag=5, win=42, target=-0.10, dir=-1)
        elif kind == "payfail":
            S.pay_fail_mult *= eff
            metric = dict(kind="pay_fail", lag=2, win=28, target=-0.15, dir=-1)
        else:
            metric = dict(kind="none", lag=0, win=0, target=0, dir=0)
            unev = "The change shipped together with other site changes, so its effect cannot be separated in the records."
        self.add(t, cat, "ux", ser, title, {"type": "website", "id": kind, "name": title}, {"eff": eff, "kind": kind}, metric,
                 owner=46, rec=50 if k % 2 else 47, opp=[48], unevaluable=unev)

    def t_cost(self, t, cat, ser):
        S = self.S
        k = sum(1 for x in S.decisions if x["tmpl"] == "cost")
        opts = [("Renegotiate courier rates (target -5%)", "courier"), ("Cut product photography to one shoot a month", "photography"),
                ("Move warehouse lighting to LED and cap AC hours", "utilities"), ("Renegotiate per-parcel rates again before Diwali", "courier")]
        title, kind = opts[k % len(opts)]
        if kind == "courier":
            eff = float(self.rng.uniform(0.92, 1.01))
            S.courier_rate *= eff
            metric = dict(kind="courier_cost", lag=3, win=28, target=-0.04, dir=-1)
        else:
            eff = float(self.rng.uniform(0.55, 1.05))
            S.expense_mult = getattr(S, "expense_mult", {})
            S.expense_mult[kind] = (t + 7, eff)
            metric = dict(kind="expense_cat", cat=kind, lag=7, win=35, target=-0.15, dir=-1)
        self.add(t, cat, "cost", ser, title, {"type": "expense", "id": kind, "name": title}, {"eff": eff, "kind": kind}, metric,
                 owner=5, rec=6 if k % 2 else 7, opp=[36 if kind != "photography" else 13])

    # ───────────────────────── customers and wholesale ─────────────────────────
    def pick_lapsed(self, t, code, u):
        S = self.S
        gap = 45 if code == "EM-WINBACK-LAPSED" else 90
        cand = []
        for i in range(len(S.cust)):
            c = S.cust[i]
            if c["wholesale"]:
                continue
            last = S.cust_last[i]
            if code == "EM-WINBACK-LAPSED":
                if S.cust_spend[i] >= 6000 and t - last >= gap:
                    cand.append(i)
            elif (last < 0 and c["acq"] < S.start) or (last >= 0 and t - last >= gap):
                cand.append(i)
        if not cand:
            return None
        w = np.array([S.lam_base[i] for i in cand]) + 1e-6
        cw = np.cumsum(w)
        j = int(np.searchsorted(cw, u * cw[-1], side="right"))
        i = cand[min(j, len(cand) - 1)]
        S.lam[i] = max(S.lam[i], 0.5 * S.lam_base[i])
        return i

    def _wholesale_plan(self):
        S = self.S
        out = {}
        d = S.start + dt.timedelta(days=9)
        k = 0
        while d <= S.W["as_of"]:
            out[d] = (S.W["wh_ids"][k % len(S.W["wh_ids"])], None)
            k += 1
            d += dt.timedelta(days=12 + (k % 3) * 2)
        out[C.WHOLESALE_SPIKE] = (S.W["wh_ids"][0], "Linen Shirts")
        return out

    def wholesale_orders(self, t):
        S = self.S
        d = S.days[t]
        if d not in self.wh_plan or S.W["scale"] < 0.05:
            return []
        cust, cat = self.wh_plan[d]
        rng = self.rng
        lines = []
        if cat:
            cand = [i for i, p in enumerate(S.prods) if p.cat == cat and S.launched[i]]
            cand.sort(key=lambda i: (-int(S.avail[i, t - 1]), i))
            cand = cand[:4]
            per = 30
        else:
            cand = [i for i in range(S.P) if S.launched[i] and S.archived[i] is None and i not in (S.hero,)
                    and S.prods[i].cat != "Linen Shirts" and S.avail[i, t - 1] >= 40]
            cand = [cand[j] for j in rng.permutation(len(cand))[:3 + int(rng.integers(0, 3))]] if cand else []
            per = 10 + int(rng.integers(0, 10))
        for i in sorted(cand):
            p = S.prods[i]
            for v, c in zip(p.vids, p.curve):
                q = int(round(per * c * len(p.vids) / 4.0))
                if q > 0 and S.von[v] - S.vres[v] >= q:
                    lines.append((i, v, q))
        if not lines:
            return []
        return [dict(kind="wholesale", cust=cust, lines=lines)]
