"""Organisational memory for WovenWhale (Simulated): decisions with measured outcomes, meetings,
internal discussions (with verification against the records), commitments, incidents and the
memory index. Every number quoted in text is computed from the generated transactions; every
evidence citation points at a real generated row.
"""
from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict

import numpy as np

from . import config as C
from .policies import meeting_calendar
from .world import day_ts

D = C.D
IST = C.IST


def inr(x: float) -> str:
    x = float(x)
    if abs(x) >= 1e7:
        return f"INR {x / 1e7:.2f} crore"
    if abs(x) >= 1e5:
        return f"INR {x / 1e5:.2f} lakh"
    return f"INR {x:,.0f}"


def ev(table, id_, label):
    return {"table": table, "id": id_, "label": label}


def ent(typ, id_, name):
    return {"type": typ, "id": id_, "name": name}


def emp_e(i):
    return ent("employee", i, C.EMP[i][1])


# ───────────────────────── analytics over the final records ─────────────────────────
class Ana:
    def __init__(self, W, S, R):
        self.W, self.S, self.R = W, S, R
        T, P = S.T, S.P
        self.T, self.P, self.days, self.start = T, P, S.days, S.start
        self.prods = S.prods
        self.U = np.zeros((P, T))
        self.Uw = np.zeros((P, T))
        self.REV = np.zeros((P, T))
        self.GP = np.zeros((P, T))
        self.orders_day = np.zeros(T)
        self.net_day = np.zeros(T)
        self.disc_day = np.zeros(T)
        self.cust_orders_day = defaultdict(list)
        for o in S.orders:
            if o.final == "cancelled":
                continue
            self.orders_day[o.t] += 1
            self.net_day[o.t] += o.net / 100.0
            self.disc_day[o.t] += o.disc / 100.0
            self.cust_orders_day[o.cust].append(o.t)
            for li in range(o.l0, o.l1):
                i = S.LP[li]
                q = S.LQ[li]
                lt = (S.LPRICE[li] * q - S.LDISC[li]) / 100.0
                if o.wholesale:
                    self.Uw[i, o.t] += q
                    continue
                self.U[i, o.t] += q
                self.REV[i, o.t] += lt
                self.GP[i, o.t] += lt - S.prods[i].cost * q
        self.AV, self.OH = S.avail, S.onhand
        # deliveries
        self.deliv = []
        for o in S.orders:
            if o.ship is None or o.ship_state[0] != "delivered":
                continue
            sh = o.ship
            ft = sh["final_t"]
            self.deliv.append(dict(sid=R["ship_of"][o.oid], oid=o.oid, carrier=sh["carrier"], zone=sh["zone"], t=ft, disp=sh["disp_t"],
                                   ready=o.ready_t, late=max(0, (S.days[ft] - sh["promised"]).days), fails=sh["fails"], cust=o.cust,
                                   cost=sh["cost"], pay=o.pay))
        self.ships_all = [o for o in S.orders if o.ship is not None]
        self.rets = R["return_specs"]
        # campaigns
        self.spend = defaultdict(lambda: np.zeros(T))
        self.clicks = defaultdict(lambda: np.zeros(T))
        for (k, t, sp, im, cl) in S.camp_daily:
            self.spend[k][t] += sp
            self.clicks[k][t] += cl
        self.att = defaultdict(lambda: np.zeros(T))
        self.att_n = defaultdict(lambda: np.zeros(T))
        self.att_new = defaultdict(lambda: np.zeros(T))
        self.att_orders = defaultdict(list)
        for o in S.orders:
            if o.camp is None or o.final == "cancelled":
                continue
            self.att[o.camp][o.t] += o.net / 100.0
            self.att_n[o.camp][o.t] += 1
            self.att_new[o.camp][o.t] += 1 if o.first else 0
            self.att_orders[o.camp].append(o.oid)
        self.fam_of = {k: c["family"] for k, c in enumerate(S.camps)}
        # web funnel
        self.chk = np.zeros(T)
        self.conv = np.zeros(T)
        self.payfail = np.zeros(T)
        seen_chk, seen_ord = set(), set()
        for row in R["web_events"]:
            t = (row[1].astimezone(IST).date() - self.start).days
            if row[4] == "checkout_started" and row[2] not in seen_chk:
                seen_chk.add(row[2])
                self.chk[t] += 1
            elif row[4] == "order_created" and row[2] not in seen_ord:
                seen_ord.add(row[2])
                self.conv[t] += 1
            elif row[4] == "payment_failed":
                self.payfail[t] += 1
        self.tix = R["tix"]
        self.exp = defaultdict(lambda: np.zeros(T))
        self.exp_rows = defaultdict(list)
        for row in R["expenses"]:
            t = (row[1] - self.start).days
            self.exp[row[2]][t] += float(row[5])
            self.exp_rows[row[2]].append((t, row[0], f"{row[4]} {row[6]}"))
        self.so_eps = self._episodes()

    def ti(self, d):
        return (d - self.start).days

    def ds(self, t):
        d = self.days[max(0, min(t, self.T - 1))]
        return f"{d.day} {d:%b}"

    def snap(self, i, t):
        t = max(self.S.launch_t[i], min(t, self.T - 1), 0)
        return ev("inventory_snapshots", f"{self.prods[i].id}:{self.days[t]}", f"{self.prods[i].sku} on {self.days[t]:%d %b}: {int(self.AV[i, t])} available")

    def _episodes(self):
        eps = []
        for i in range(self.P):
            lt = max(0, self.S.launch_t[i])
            t = lt
            while t < self.T:
                if self.AV[i, t] <= 0:
                    e = t
                    while e + 1 < self.T and self.AV[i, e + 1] <= 0:
                        e += 1
                    eps.append(dict(p=i, ts=t, te=e, n=e - t + 1, lost=float(self.S.lost[i, t:e + 1].sum())))
                    t = e + 1
                else:
                    t += 1
        return eps

    # windowed helpers
    def norm_units(self, i, a, b):
        a, b = max(0, a), min(self.T, b)
        tot = self.U[:, a:b].sum()
        return self.U[i, a:b].sum() / tot if tot > 0 else 0.0, float(self.U[i, a:b].sum()) / max(1, b - a)

    def week_rev(self, t_end):
        return float(self.net_day[max(0, t_end - 7):t_end].sum())

    def late_rate(self, a, b, carrier=None, zone=None):
        v = [x for x in self.deliv if a <= x["t"] < b and (carrier is None or x["carrier"] == carrier) and (zone is None or x["zone"] == zone)]
        return (sum(1 for x in v if x["late"] > 0) / len(v)) if v else None, len(v), v

    def po_ontime(self, a, b, sup=None, prod=None, asof=None):
        asof = self.T - 1 if asof is None else asof
        rows = []
        for po in self.S.pos:
            if po["cancelled"] or po["launch"] or not (a <= po["promised_t"] < b) or po["promised_t"] > asof:
                continue
            if sup is not None and po["sup"] != sup:
                continue
            if prod is not None and po["p"] != prod:
                continue
            rows.append(po)
        ok = [po for po in rows if po["recv_t"] <= po["promised_t"]]
        return (len(ok) / len(rows)) if rows else None, len(rows), rows

    def fam_stats(self, fam, a, b):
        a, b = max(0, a), min(self.T, b)
        sp = rv = n = nn = 0.0
        ids = []
        for k, c in enumerate(self.S.camps):
            if c["family"] != fam:
                continue
            sp += self.spend[k][a:b].sum()
            rv += self.att[k][a:b].sum()
            n += self.att_n[k][a:b].sum()
            nn += self.att_new[k][a:b].sum()
            if self.spend[k][a:b].sum() > 0:
                ids.append(c["id"])
        return sp, rv, n, nn, ids


def classify(change, target, direction):
    if change is None:
        return None
    if direction > 0:
        return "success" if change >= target else ("partial" if change > 0 else "failed")
    return "success" if change <= target else ("partial" if change < 0 else "failed")


def pct(x):
    return f"{x * 100:+.0f}%"


# ───────────────────────── outcome measurement per metric kind ─────────────────────────
def measure(A: Ana, d: dict):
    S, mt = A.S, d["metric"]
    t, kind = d["t"], mt["kind"]
    lag, win = mt.get("lag", 0), mt.get("win", 28)
    a, b = t + lag, t + lag + win
    T = A.T
    out = dict(cls=None, text=None, evid=[], var=None, review=b)
    if kind == "none":
        return out
    if b > T and kind not in ("hero_po",):
        out["pending"] = True
        return out
    prods = A.prods
    if kind in ("product_gp", "product_units"):
        i = mt["pid"]
        sb, rb = A.norm_units(i, t - 28, t)
        sa, ra = A.norm_units(i, a, b)
        gb = A.GP[i, max(0, t - 28):t].sum() / max(1e-9, A.GP[:, max(0, t - 28):t].sum())
        ga = A.GP[i, a:b].sum() / max(1e-9, A.GP[:, a:b].sum())
        if kind == "product_gp":
            ch = (ga / gb - 1) if gb > 0 else None
            out["text"] = (f"{prods[i].sku} share of company gross profit moved from {gb * 100:.2f}% to {ga * 100:.2f}% ({pct(ch) if ch is not None else 'n/a'}); "
                           f"units/day {rb:.2f} -> {ra:.2f} (share {sb * 100:.2f}% -> {sa * 100:.2f}%).")
        else:
            ch = (sa / sb - 1) if sb > 0 else None
            out["text"] = f"{prods[i].sku} units/day {rb:.2f} -> {ra:.2f}; share of company units {sb * 100:.2f}% -> {sa * 100:.2f}% ({pct(ch) if ch is not None else 'n/a'})."
        if A.U[i, max(0, t - 28):t].sum() + A.U[i, a:b].sum() < 8:
            out["unev"] = f"Too few units ({A.U[i, max(0, t - 28):b].sum():.0f}) in the two windows to measure an effect."
        out["cls"] = classify(ch, mt["target"], 1)
        out["var"] = dict(metric="change in share", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [A.snap(i, b - 1), ev("products", prods[i].id, prods[i].sku)] + _order_ev(A, i, a, b, 3)
    elif kind == "promo":
        k = mt["promo"]
        pr = S.promos[k]
        s, e = A.ti(pr["start"]), A.ti(pr["end"])
        if e >= T:
            out["pending"] = True
            return out
        idx = [i for i, p in enumerate(prods) if p.cat == pr["scope"]]
        pre_a = max(0, s - 14)
        u_pre = A.U[idx, pre_a:s].sum() / max(1, s - pre_a)
        u_in = A.U[idx, s:e + 1].sum() / (e - s + 1)
        g_pre = A.GP[idx, pre_a:s].sum() / max(1, s - pre_a)
        g_in = A.GP[idx, s:e + 1].sum() / (e - s + 1)
        up = (u_in / u_pre - 1) if u_pre > 0 else None
        gch = (g_in / g_pre - 1) if g_pre > 0 else None
        overl = [p["code"] for p in S.promos if p["scope"] is None and p["kind"] == "promo" and p["start"] <= pr["end"] and p["end"] >= pr["start"]]
        out["text"] = (f"{pr['code']} ({pr['scope']}, {pr['pct']}% off, {pr['start']:%d %b}-{pr['end']:%d %b}): units/day {u_pre:.1f} -> {u_in:.1f} "
                       f"({pct(up) if up is not None else 'n/a'}), gross profit/day {inr(g_pre)} -> {inr(g_in)} ({pct(gch) if gch is not None else 'n/a'}).")
        if overl:
            out["unev"] = f"Overlapped the sitewide {', '.join(overl)} sale, so the category offer's own effect cannot be separated."
        if up is None:
            out["cls"] = None
        elif up >= mt["target"] and gch is not None and gch >= 0.0:
            out["cls"] = "success"
        elif up > 0:
            out["cls"] = "partial"
        else:
            out["cls"] = "failed"
        out["var"] = dict(metric="unit uplift", expected=mt["target"], actual=None if up is None else round(up, 4), unit="ratio",
                          gross_profit_change=None if gch is None else round(gch, 4))
        out["evid"] = [ev("promotions", k + 1, pr["code"])] + [A.snap(i, e) for i in idx[:2]] + _promo_orders(A, k, 3)
        out["review"] = e + 1
    elif kind == "linen":
        k = next(j for j, p in enumerate(S.promos) if p["code"] == "LINEN15")
        pr = S.promos[k]
        s, e = A.ti(pr["start"]), A.ti(pr["end"])
        idx = [i for i, p in enumerate(prods) if p.cat == "Linen Shirts"]
        u_pre = A.U[idx, s - 14:s].sum() / 14
        u_in = A.U[idx, s:e + 1].sum() / (e - s + 1)
        g_pre = A.GP[idx, s - 14:s].sum() / 14
        g_in = A.GP[idx, s:e + 1].sum() / (e - s + 1)
        oh0 = int(A.OH[idx, s - 1].sum())
        oh1 = int(A.OH[idx, e].sum())
        cost0 = sum(float(A.OH[i, s - 1]) * prods[i].cost for i in idx)
        cost1 = sum(float(A.OH[i, e]) * prods[i].cost for i in idx)
        up = u_in / u_pre - 1 if u_pre else 0.0
        gch = g_in / g_pre - 1 if g_pre else 0.0
        out["text"] = (f"During LINEN15 retail linen units/day rose from {u_pre:.1f} to {u_in:.1f} ({pct(up)}) but gross profit/day went "
                       f"{inr(g_pre)} -> {inr(g_in)} ({pct(gch)}). Linen on hand fell from {oh0} to {oh1} units; stock at cost fell from "
                       f"{inr(cost0)} to {inr(cost1)}, so roughly {inr(cost0 - cost1)} of working capital was released while most of the overstock remains.")
        out["cls"] = "partial" if up > 0 else "failed"
        if up >= mt["target"] and gch >= 0 and oh1 < 0.6 * oh0:
            out["cls"] = "success"
        out["var"] = dict(metric="unit uplift", expected=mt["target"], actual=round(up, 4), unit="ratio", gross_profit_change=round(gch, 4),
                          working_capital_released_inr=round(cost0 - cost1, 2))
        out["evid"] = [ev("promotions", k + 1, "LINEN15")] + [A.snap(i, e) for i in idx[:3]] + _promo_orders(A, k, 3)
        out["review"] = e + 1
    elif kind == "stockout_days":
        i = mt["pid"]
        nb = int((A.AV[i, max(0, t - 42):t] <= 0).sum())
        na = int((A.AV[i, a:b] <= 0).sum())
        out["text"] = f"{prods[i].sku}: {nb} stockout days in the 42 days before vs {na} in the 42 days after (from {A.ds(a)})."
        ch = (na - nb) / nb if nb > 0 else (0.0 if na == 0 else 1.0)
        if nb == 0 and na == 0:
            out["cls"] = "partial"
            out["text"] += " No stockouts either side, so the extra buffer mainly added carrying cost."
        else:
            out["cls"] = "success" if (na <= 0.5 * nb and na <= 3) else ("partial" if na < nb else "failed")
        out["var"] = dict(metric="stockout days", expected=round(nb * 0.5, 1), actual=na, unit="days", before=nb)
        out["evid"] = [A.snap(i, a + int(np.argmin(A.AV[i, a:b])) if b > a else a), A.snap(i, b - 1)] + _po_ev(A, i, a, b, 2)
    elif kind == "onhand":
        i = mt["pid"]
        ob = float(A.OH[i, max(0, t - 28):t].mean())
        oa = float(A.OH[i, a:b].mean())
        na = int((A.AV[i, a:b] <= 0).sum())
        ch = oa / ob - 1 if ob else None
        out["text"] = f"{prods[i].sku}: average on hand {ob:.0f} -> {oa:.0f} units ({pct(ch) if ch is not None else 'n/a'}); {na} stockout days in the review window."
        cls = classify(ch, mt["target"], -1)
        if cls == "success" and na > 3:
            cls = "partial"
        out["cls"] = cls
        out["var"] = dict(metric="average on-hand units", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio", stockout_days=na)
        out["evid"] = [A.snap(i, t - 1), A.snap(i, b - 1)]
    elif kind in ("po_ontime_product", "po_ontime_supplier", "hero_switch"):
        if kind == "po_ontime_supplier":
            sup = mt["sup"]
            rb, nb, _ = A.po_ontime(t - 90, t, sup=sup)
            ra, na, rows = A.po_ontime(a, b, sup=sup)
            label = C.SUP[sup][2]
        elif kind == "hero_switch":
            hp = [S.hero, S.pidx[C.HERO2_SKU]]
            rb, nb, _ = A.po_ontime(t - 90, t, sup=1)
            rows = [po for i_ in hp for po in A.po_ontime(a, b, prod=i_)[2]]
            na = len(rows)
            ra = (sum(1 for po in rows if po["recv_t"] <= po["promised_t"]) / na) if na else None
            label = f"{prods[S.hero].sku}/{C.HERO2_SKU} (new unit) vs {C.SUP[1][2]}"
        else:
            i = mt.get("pid", S.hero)
            sup = mt.get("sup", 2)
            rb, nb, _ = A.po_ontime(t - 90, t, prod=i)
            ra, na, rows = A.po_ontime(a, b, prod=i)
            label = prods[i].sku
        if na < (1 if kind == "hero_switch" else 2):
            out["unev"] = f"Only {na} purchase order(s) for {label} fell due in the review window."
        ch = None if ra is None or rb is None else ra - rb
        out["text"] = (f"{label}: on-time PO rate {('n/a' if rb is None else f'{rb * 100:.0f}%')} ({nb} POs) before vs "
                       f"{('n/a' if ra is None else f'{ra * 100:.0f}%')} ({na} POs) after.")
        if kind == "po_ontime_supplier":
            out["cls"] = classify(ch, mt["target"], 1) if ch is not None else None
        else:
            out["cls"] = None if ra is None else ("success" if ra >= mt["target"] else ("partial" if ra >= 0.6 else "failed"))
        if kind == "hero_switch":
            i = S.hero
            nb2 = int((A.AV[i, max(0, t - 42):t] <= 0).sum())
            na2 = int((A.AV[i, a:b] <= 0).sum())
            cb = float(np.mean([po["cost"] for po in S.pos if po["p"] == i and po["sup"] == 1])) if any(po["p"] == i and po["sup"] == 1 for po in S.pos) else 0
            ca = float(np.mean([po["cost"] for po in S.pos if po["p"] == i and po["sup"] == 2] or [0]))
            out["text"] += f" Stockout days for {prods[i].sku}: {nb2} in the 42 days before vs {na2} in the {win} days after. Unit cost {inr(cb)} -> {inr(ca)}."
            if out["cls"] == "success" and na2 > 3:
                out["cls"] = "partial"
        out["var"] = dict(metric="on-time PO rate", expected=mt["target"], actual=None if ra is None else round(ra, 4), unit="share", before=None if rb is None else round(rb, 4))
        out["evid"] = [ev("purchase_orders", po["id"], f"PO-{po['id']:04d} promised {po['promised']:%d %b}, "
                          + (f"received {po['recv_date']:%d %b}" if po["recv_date"] else po["status"])) for po in rows[:4]]
    elif kind == "hero_po":
        i = S.hero
        e = t
        while e < T and A.AV[i, e] <= 0:
            e += 1
        open_pos = [po for po in S.pos if po["p"] == i and po["ord_t"] <= t and po["recv_t"] > t and not po["cancelled"]]
        late = [po for po in open_pos if po["recv_t"] > po["promised_t"]]
        out["text"] = (f"{prods[i].sku} stayed at zero availability until {A.ds(e)} ({e - t} more days); {len(late)} of {len(open_pos)} open PO(s) "
                       f"arrived after their promised date despite the expedite request. {int(S.lost[i, t:e].sum())} units of demand were lost in that period.")
        out["cls"] = "failed" if e - t > 7 else ("partial" if e - t > 3 else "success")
        out["var"] = dict(metric="days to restock", expected=7, actual=e - t, unit="days")
        out["evid"] = [A.snap(i, t), A.snap(i, min(e, T - 1))] + [ev("purchase_orders", po["id"], f"PO-{po['id']:04d}") for po in open_pos]
        out["review"] = min(T - 1, e)
    elif kind == "xl_returns":
        i = S.qsku
        qb = S.qbatch_t or t - 30
        dur = [r for r in A.rets if S.LP[r["li"]] == i and S.vsize[S.LV[r["li"]]] == "XL" and qb <= r["o"].ship["disp_t"] < t]
        aft = [r for r in A.rets if S.LP[r["li"]] == i and S.vsize[S.LV[r["li"]]] == "XL" and a <= r["o"].ship["disp_t"] < b - 14]
        nd = _delivered_units(A, i, "XL", qb, t, by_disp=True)
        na = _delivered_units(A, i, "XL", a, b - 14, by_disp=True)
        rb = len(dur) / nd if nd else None
        ra = len(aft) / na if na else None
        out["text"] = (f"{prods[i].sku} XL return rate {('n/a' if rb is None else f'{rb * 100:.0f}%')} ({len(dur)} of {nd} delivered) while the defective batch was on sale vs "
                       f"{('n/a' if ra is None else f'{ra * 100:.0f}%')} ({len(aft)} of {na}) after the quarantine.")
        out["cls"] = None if ra is None else ("success" if ra <= mt["target"] else ("partial" if rb and ra < rb else "failed"))
        if na < 4:
            out["unev"] = f"Only {na} XL units of {prods[i].sku} were delivered after the quarantine."
        out["var"] = dict(metric="XL return rate", expected=mt["target"], actual=None if ra is None else round(ra, 4), unit="share", before=None if rb is None else round(rb, 4))
        out["evid"] = [ev("returns", r["id"], f"Return #{r['id']} ({r['reason']})") for r in dur[:3]] + [A.snap(i, t)]
    elif kind == "checkout":
        rel = mt["rel"]
        go = next(r[1] for r in C.RELEASES if r[0] == rel)
        g = A.ti(go.date())
        if mt.get("base_rel"):
            bs = A.ti(next(r[1] for r in C.RELEASES if r[0] == mt["base_rel"]).date()) + 1
            cb = A.conv[bs:g].sum() / max(1, A.chk[bs:g].sum())
        else:
            cb = A.conv[max(0, g - 14):g].sum() / max(1, A.chk[max(0, g - 14):g].sum())
        e = min(T, g + 1 + win)
        ca = A.conv[g + 1:e].sum() / max(1, A.chk[g + 1:e].sum())
        if e > T or g + 1 + win > T:
            out["pending"] = True
            return out
        ch = ca / cb - 1 if cb else None
        out["text"] = f"Checkout conversion (order_created / checkout_started sessions) {cb * 100:.1f}% before vs {ca * 100:.1f}% after {rel} ({pct(ch) if ch is not None else 'n/a'})."
        out["cls"] = classify(ch, mt["target"], 1) if mt["target"] > 0 else ("success" if ch is not None and ch >= -0.02 else "failed")
        out["var"] = dict(metric="checkout conversion", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = _web_ev(A, rel, 3)
        out["review"] = e
    elif kind == "late_rate":
        rb, nb, _ = A.late_rate(t - 28, t)
        ra, na, v = A.late_rate(a, b)
        eb, _, _ = A.late_rate(t - 28, t, carrier=C.DEGRADED_CARRIER)
        ch = ra / rb - 1 if rb else None
        out["text"] = (f"Late-delivery rate across carriers {rb * 100:.1f}% ({nb} deliveries) in the 28 days before vs {ra * 100:.1f}% ({na}) after; "
                       f"{C.DEGRADED_CARRIER} alone had been {eb * 100:.1f}% late before the shift.")
        out["cls"] = classify(ch, mt["target"], -1)
        out["var"] = dict(metric="late-delivery rate", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [ev("shipments", x["sid"], f"{x['carrier']} delivery {x['late']} day(s) late") for x in v if x["late"] > 0][:4]
    elif kind == "zone_late":
        z = mt["zone"]
        rb, nb, _ = A.late_rate(t - 28, t, zone=z)
        ra, na, v = A.late_rate(a, b, zone=z)
        ch = (ra / rb - 1) if (rb and ra is not None) else None
        out["text"] = f"{z} zone late-delivery rate {('n/a' if rb is None else f'{rb * 100:.1f}%')} ({nb}) before vs {('n/a' if ra is None else f'{ra * 100:.1f}%')} ({na}) after."
        out["cls"] = classify(ch, mt["target"], -1)
        if na < 15:
            out["unev"] = f"Only {na} deliveries in the {z} zone in the review window."
        out["var"] = dict(metric="late-delivery rate", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [ev("shipments", x["sid"], f"{x['carrier']} {x['zone']} delivery, {x['late']}d late") for x in v[:3]]
    elif kind in ("family_roas", "family_rev_per_spend", "family_cac"):
        f = mt["fam"]
        sb, vb, nb, nnb, idb = A.fam_stats(f, t - 21, t)
        sa, va, na, nna, ida = A.fam_stats(f, a, b)
        rb, ra = (vb / sb if sb else None), (va / sa if sa else None)
        if kind == "family_roas":
            ch = ra
            out["cls"] = None if ra is None else ("success" if ra >= mt["target"] and va >= vb else ("partial" if ra >= 1.0 else "failed"))
            out["text"] = f"{f}: ROAS {rb:.2f} -> {ra:.2f} after the increase; attributed net sales {inr(vb)} -> {inr(va)} on spend {inr(sb)} -> {inr(sa)} (21-day windows)."
            out["var"] = dict(metric="ROAS", expected=mt["target"], actual=None if ra is None else round(ra, 3), unit="x", before=None if rb is None else round(rb, 3))
        elif kind == "family_rev_per_spend":
            ch = (ra / rb - 1) if (ra is not None and rb) else None
            out["cls"] = classify(ch, mt["target"], 1)
            out["text"] = f"{f}: spend {inr(sb)} -> {inr(sa)}, attributed net sales {inr(vb)} -> {inr(va)}; ROAS {rb:.2f} -> {ra:.2f} ({pct(ch) if ch is not None else 'n/a'})."
            out["var"] = dict(metric="ROAS change", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        else:
            cacb = sb / nnb if nnb else None
            caca = sa / nna if nna else None
            ch = (caca / cacb - 1) if (cacb and caca) else None
            out["cls"] = classify(ch, mt["target"], -1) if ch is not None else None
            out["text"] = (f"{f}: cost per new customer {('n/a' if cacb is None else inr(cacb))} -> {('n/a' if caca is None else inr(caca))}; "
                           f"ROAS {rb:.2f} -> {ra:.2f}; spend {inr(sb)} -> {inr(sa)}.")
            out["var"] = dict(metric="CAC change", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [ev("marketing_campaigns", x, "campaign") for x in (ida or idb)[:2]] + _att_order_ev(A, f, a, b, 2)
    elif kind == "cohort_orders":
        coh = set(mt["cohort"])
        if len(coh) < 10:
            out["unev"] = f"Cohort too small ({len(coh)} customers)."
        ob = sum(1 for c in coh for x in A.cust_orders_day.get(c, []) if t - 28 <= x < t)
        oa = sum(1 for c in coh for x in A.cust_orders_day.get(c, []) if a <= x < b)
        tb = float(A.orders_day[max(0, t - 28):t].sum())
        ta = float(A.orders_day[a:b].sum())
        sb, sa = ob / max(tb, 1), oa / max(ta, 1)
        ch = sa / sb - 1 if sb else None
        out["text"] = f"Orders from the {len(coh)}-customer cohort: {ob} in the 28 days before vs {oa} after; share of all orders {sb * 100:.1f}% -> {sa * 100:.1f}%."
        out["cls"] = classify(ch, mt["target"], 1)
        out["var"] = dict(metric="cohort share of orders", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [ev("orders", oid, "order from cohort") for oid in _cohort_orders(A, coh, a, b, 3)]
    elif kind == "new_repeat":
        def rr(x0, x1):
            firsts = [(o.cust, o.t) for o in S.orders if x0 <= o.t < x1 and o.first and o.final != "cancelled"]
            rep_ = sum(1 for c, ft in firsts if any(ft < y <= ft + 30 for y in A.cust_orders_day.get(c, [])))
            return (rep_ / len(firsts) if firsts else None), len(firsts)
        if t + 60 > T:
            out["pending"] = True
            return out
        rb, nb = rr(t - 30, t)
        ra, na = rr(t, t + 30)
        ch = (ra / rb - 1) if (rb and ra is not None) else None
        out["text"] = (f"30-day repeat rate of first-time buyers: {('n/a' if rb is None else f'{rb * 100:.1f}%')} ({nb} buyers acquired in the 30 days before) vs "
                       f"{('n/a' if ra is None else f'{ra * 100:.1f}%')} ({na} acquired in the 30 days after the series started).")
        out["cls"] = classify(ch, mt["target"], 1)
        out["var"] = dict(metric="30-day repeat rate", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [ev("orders", o.oid, o.no) for o in S.orders if t <= o.t < t + 30 and o.first][:3]
        out["review"] = t + 60
    elif kind == "clearance":
        pids = mt["pids"]
        stock0 = sum(int(A.OH[i, t - 1]) for i in pids)
        sold = float(sum(A.U[i, a:b].sum() + A.Uw[i, a:b].sum() for i in pids))
        st = sold / stock0 if stock0 else None
        out["text"] = f"Sold {sold:.0f} of {stock0} units on hand at the decision ({('n/a' if st is None else f'{st * 100:.0f}%')}) within {win} days at clearance prices."
        out["cls"] = None if st is None else ("success" if st >= mt["target"] else ("partial" if st >= 0.25 else "failed"))
        if stock0 < 5:
            out["obsolete"] = "Stock had already run down before the clearance price took effect."
        out["var"] = dict(metric="sell-through", expected=mt["target"], actual=None if st is None else round(st, 4), unit="share")
        out["evid"] = [A.snap(i, b - 1) for i in pids[:3]] + [ev("products", prods[i].id, prods[i].sku) for i in pids[:3]]
    elif kind in ("size_returns", "size_returns_all"):
        pids = [mt["pid"]] if kind == "size_returns" else list(range(A.P))
        sel = lambda r, x0, x1: S.LP[r["li"]] in pids and r["reason"] == "size_issue" and not r["defect"] and x0 <= r["final_t"] < x1
        nb_r = [r for r in A.rets if sel(r, t - 49, t - 5)]
        na_r = [r for r in A.rets if sel(r, a, b - 12)]
        db = sum(_delivered_units(A, i, None, t - 49, t - 5) for i in pids)
        da = sum(_delivered_units(A, i, None, a, b - 12) for i in pids)
        rb = len(nb_r) / db if db else None
        ra = len(na_r) / da if da else None
        ch = (ra / rb - 1) if (rb and ra is not None) else None
        lab = prods[pids[0]].sku if kind == "size_returns" else "all products"
        out["text"] = f"Size-related return rate for {lab}: {('n/a' if rb is None else f'{rb * 100:.1f}%')} ({len(nb_r)}/{db}) before vs {('n/a' if ra is None else f'{ra * 100:.1f}%')} ({len(na_r)}/{da}) after."
        out["cls"] = classify(ch, mt["target"], -1)
        if (db < 15 or da < 15) and kind == "size_returns":
            out["unev"] = f"Too few deliveries of {lab} ({db} before, {da} after) to measure the return rate."
        out["var"] = dict(metric="size-return rate", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [ev("returns", r["id"], f"size return #{r['id']}") for r in (na_r or nb_r)[:3]]
    elif kind == "pay_fail":
        bad = (A.ti(C.BAD_RELEASE_START.date()), A.ti(C.BAD_RELEASE_END.date()) + 1)
        def rate(x0, x1):
            n = f = 0
            for o in S.orders:
                if x0 <= o.t < x1 and o.pay == "prepaid" and o.chan in ("web", "app") and not (bad[0] <= o.t < bad[1]):
                    n += 1
                    f += o.fails
            return (f / n if n else None), n
        rb, nb = rate(t - 28, t)
        ra, na = rate(a, b)
        ch = (ra / rb - 1) if (rb and ra is not None) else None
        out["text"] = f"Failed payment attempts per prepaid web/app order {('n/a' if rb is None else f'{rb:.3f}')} ({nb}) before vs {('n/a' if ra is None else f'{ra:.3f}')} ({na}) after (bad-release days excluded)."
        out["cls"] = classify(ch, mt["target"], -1)
        out["var"] = dict(metric="failed attempts per order", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = _payfail_ev(A, a, b, 3)
    elif kind == "first_response":
        def med(x0, x1):
            v = [x["frt_h"] for x in A.tix if x0 <= A.ti(x["ts"].astimezone(IST).date()) < x1]
            return (float(np.median(v)) if v else None), len(v)
        mb, nb = med(t - 28, t)
        ma, na = med(a, b)
        ch = (ma / mb - 1) if (mb and ma is not None) else None
        out["text"] = f"Median first-response time {mb:.1f} h ({nb} tickets) before vs {ma:.1f} h ({na} tickets) in the festive window after the contract agents joined."
        out["cls"] = classify(ch, mt["target"], -1)
        out["var"] = dict(metric="median first-response hours", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [ev("support_tickets", x["id"], f"ticket {x['id']}") for x in A.tix if a <= A.ti(x["ts"].astimezone(IST).date()) < b and x.get("assignee") in (26, 27)][:3]
    elif kind == "dispatch_lag":
        def lag_(x0, x1):
            v = [o.disp_t - o.ready_t for o in A.ships_all if x0 <= o.disp_t < x1 and o.ready_t is not None]
            return (float(np.mean(v)) if v else None), len(v)
        lb, nb = lag_(t - 28, t)
        la, na = lag_(a, b)
        out["text"] = f"Average days from ready-to-ship to dispatch {lb:.2f} ({nb} orders) before vs {la:.2f} ({na}) during the peak with temporary packers."
        out["cls"] = None if la is None else ("success" if la <= mt["target"] else ("partial" if la < 2.0 else "failed"))
        out["var"] = dict(metric="dispatch lag days", expected=mt["target"], actual=None if la is None else round(la, 3), unit="days")
        out["evid"] = [ev("expenses", x[1], "festive packer wages") for x in A.exp_rows["salaries"] if a <= x[0] < b and "Casual labour" in x[2]][:2]
    elif kind == "cat_stockout":
        idx = [i for i, p in enumerate(prods) if p.cat == mt["cat"]]
        nb = int(sum((A.AV[i, max(0, t - win):t] <= 0).sum() for i in idx if A.S.launch_t[i] < t - win))
        na = int(sum((A.AV[i, a:b] <= 0).sum() for i in idx if A.S.launch_t[i] < t - win))
        out["text"] = f"{mt['cat']} stockout SKU-days (SKUs live before the decision): {nb} in the {win} days before vs {na} during the festive window."
        ch = (na - nb) / nb if nb else (0.0 if na == 0 else 1.0)
        out["cls"] = "success" if (na <= 0.5 * nb or na == 0) else ("partial" if na < nb else "failed")
        out["var"] = dict(metric="stockout SKU-days", expected=round(0.5 * nb, 1), actual=na, unit="SKU-days", before=nb)
        out["evid"] = [A.snap(i, b - 1) for i in idx[:3]]
    elif kind == "pack_cost":
        pb = A.exp["packaging"][max(0, a - 42):a].sum() / max(1, A.orders_day[max(0, a - 42):a].sum())
        pa = A.exp["packaging"][a:b].sum() / max(1, A.orders_day[a:b].sum())
        dmg = lambda x0, x1: sum(1 for r in A.rets if r["reason"] == "damaged_in_transit" and x0 <= r["final_t"] < x1) / max(1, len([x for x in A.deliv if x0 <= x["t"] < x1]))
        db_, da_ = dmg(a - 42, a), dmg(a, b)
        ch = pa / pb - 1
        out["text"] = (f"Packaging cost per order {inr(pb)} -> {inr(pa)} ({pct(ch)}); but damaged-in-transit returns per delivery rose from "
                       f"{db_ * 100:.2f}% to {da_ * 100:.2f}%.")
        cls = classify(ch, mt["target"], -1)
        if cls == "success" and da_ > 1.3 * db_:
            cls = "partial"
        out["cls"] = cls
        out["var"] = dict(metric="packaging cost per order", expected=mt["target"], actual=round(ch, 4), unit="ratio", damaged_rate_before=round(db_, 4), damaged_rate_after=round(da_, 4))
        out["evid"] = [ev("expenses", x[1], "packaging") for x in A.exp_rows["packaging"] if a <= x[0] < b][:2] + \
                      [ev("returns", r["id"], "damaged in transit") for r in A.rets if r["reason"] == "damaged_in_transit" and a <= r["final_t"] < b][:2]
    elif kind == "expense_cat":
        cat = mt["cat"]
        pb = A.exp[cat][max(0, t - 60):t].sum() / max(1, min(60, t))
        pa = A.exp[cat][a:b].sum() / max(1, b - a)
        ch = pa / pb - 1 if pb else None
        out["text"] = f"{cat} spend per day {inr(pb)} -> {inr(pa)} ({pct(ch) if ch is not None else 'n/a'})."
        out["cls"] = classify(ch, mt["target"], -1)
        out["var"] = dict(metric=f"{cat} spend/day", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [ev("expenses", x[1], cat) for x in A.exp_rows[cat] if a <= x[0] < b][:3]
    elif kind == "courier_cost":
        def cpp(x0, x1):
            v = [o.ship["cost"] / max(1, o.ship["units"]) for o in A.ships_all if x0 <= o.ship["disp_t"] < x1 and o.ship["rto_t"] is None]
            return float(np.mean(v)) if v else None
        cb, ca = cpp(t - 28, t), cpp(a, b)
        ch = ca / cb - 1 if (cb and ca) else None
        out["text"] = f"Courier cost per unit shipped {inr(cb)} -> {inr(ca)} ({pct(ch) if ch is not None else 'n/a'}); mix shifts between carriers also move this number."
        out["cls"] = classify(ch, mt["target"], -1)
        out["var"] = dict(metric="courier cost per unit", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [ev("shipments", A.R["ship_of"][o.oid], "shipment cost") for o in A.ships_all if a <= o.ship["disp_t"] < b][:3]
    elif kind == "channel_rev":
        def rev(x0, x1):
            return sum(o.net / 100.0 for o in S.orders if x0 <= o.t < x1 and o.chan == mt["chan"] and o.final != "cancelled")
        rb, ra = rev(t - 56, t), rev(a, b)
        ch = ra / rb - 1 if rb else None
        out["text"] = f"{mt['chan']} net sales {inr(rb)} in the 56 days before vs {inr(ra)} after."
        out["cls"] = classify(ch, mt["target"], 1)
        out["var"] = dict(metric="channel net sales", expected=mt["target"], actual=None if ch is None else round(ch, 4), unit="ratio")
        out["evid"] = [ev("orders", o.oid, o.no) for o in S.orders if a <= o.t < b and o.chan == mt["chan"]][:3]
    elif kind == "campaign_family_orders":
        sp, rv, n, nn, ids = A.fam_stats(mt["fam"], a, b)
        out["text"] = f"{mt['fam']} brought {n:.0f} attributed orders ({inr(rv)} net) on {inr(sp)} spend in the first {win} days (ROAS {rv / sp if sp else 0:.2f})."
        out["cls"] = "success" if n >= mt["target"] else ("partial" if n >= 0.5 * mt["target"] else "failed")
        out["var"] = dict(metric="attributed orders", expected=mt["target"], actual=int(n), unit="orders")
        out["evid"] = [ev("marketing_campaigns", x, "Marketplace B") for x in ids[:2]] + _att_order_ev(A, mt["fam"], a, b, 2)
    elif kind == "campaign_orders":
        k = next(j for j, c in enumerate(S.camps) if c["code"] == mt["code"])
        n = float(A.att_n[k].sum())
        sp = float(A.spend[k].sum())
        rv = float(A.att[k].sum())
        out["text"] = f"{mt['code']} produced {n:.0f} attributed orders ({inr(rv)}) on {inr(sp)} spend."
        out["cls"] = "success" if n >= mt["target"] else ("partial" if n >= 0.5 * mt["target"] else "failed")
        out["var"] = dict(metric="attributed orders", expected=mt["target"], actual=int(n), unit="orders")
        out["evid"] = [ev("marketing_campaigns", S.camps[k]["id"], mt["code"])] + [ev("orders", x, "attributed order") for x in A.att_orders[k][:3]]
    elif kind == "sellthrough":
        i = mt["pid"]
        lt = S.launch_t[i]
        if lt + 28 > T:
            out["pending"] = True
            return out
        opening = next((po["qty"] for po in S.pos if po["p"] == i and po["launch"]), None)
        sold = float(A.U[i, lt:lt + 28].sum())
        st = sold / opening if opening else None
        out["text"] = f"{prods[i].sku} sold {sold:.0f} units in its first 28 days against an opening buy of {opening} ({('n/a' if st is None else f'{st * 100:.0f}%')} sell-through)."
        out["cls"] = None if st is None else ("success" if st >= mt["target"] else ("partial" if st >= 0.2 else "failed"))
        out["var"] = dict(metric="28-day sell-through", expected=mt["target"], actual=None if st is None else round(st, 4), unit="share")
        out["evid"] = [A.snap(i, lt + 27), ev("products", prods[i].id, prods[i].sku)] + _order_ev(A, i, lt, lt + 28, 2)
        out["review"] = lt + 28
    return out


def _delivered_units(A, i, size, a, b, by_disp=False):
    n = 0
    S = A.S
    for x in A.deliv:
        if not (a <= (x["disp"] if by_disp else x["t"]) < b):
            continue
        o = S.orders[x["oid"] - 1]
        for li in range(o.l0, o.l1):
            if S.LP[li] == i and (size is None or S.vsize[S.LV[li]] == size):
                n += S.LQ[li]
    return n


def _order_ev(A, i, a, b, n):
    out = []
    S = A.S
    for o in S.orders:
        if o.t < a or o.final == "cancelled":
            continue
        if o.t >= b or len(out) >= n:
            break
        if any(S.LP[li] == i for li in range(o.l0, o.l1)):
            out.append(ev("orders", o.oid, f"{o.no} incl. {A.prods[i].sku}"))
    return out


def _promo_orders(A, k, n):
    return [ev("orders", o.oid, f"{o.no} used {A.S.promos[k]['code']}") for o in A.S.orders if o.promo == k][:n]


def _att_order_ev(A, fam, a, b, n):
    out = []
    for k, c in enumerate(A.S.camps):
        if c["family"] == fam:
            for oid in A.att_orders[k]:
                o = A.S.orders[oid - 1]
                if a <= o.t < b:
                    out.append(ev("orders", oid, f"{o.no} attributed to {c['code']}"))
                    if len(out) >= n:
                        return out
    return out


def _cohort_orders(A, coh, a, b, n):
    return [o.oid for o in A.S.orders if a <= o.t < b and o.cust in coh][:n]


def _web_ev(A, rel, n):
    return [ev("web_events", r[0], f"{r[4]} on {rel}") for r in A.R["web_events"] if r[10] == rel and r[4] in ("payment_failed", "order_created")][:n]


def _payfail_ev(A, a, b, n):
    return [ev("payments", p[0], f"failed attempt on order {p[1]}") for p in A.R["payments"] if p[5] == "failed" and a <= A.ti(p[2].astimezone(IST).date()) < b][:n]


def _po_ev(A, i, a, b, n):
    return [ev("purchase_orders", po["id"], f"PO-{po['id']:04d}") for po in A.S.pos if po["p"] == i and a - 20 <= po["ord_t"] < b][:n]
