"""Turn the simulation state into relational rows for the `ss` schema."""
from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict
from decimal import Decimal

import numpy as np

from . import config as C
from .operations import L_BACK, L_CANC, L_DISP, L_RES
from .world import day_ts

D = C.D


def m(paise: int) -> Decimal:
    return Decimal(int(paise)).scaleb(-2)


def r2(x: float) -> Decimal:
    return Decimal(int(round(float(x) * 100))).scaleb(-2)


def slug(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-")


def assemble(W, S) -> dict:
    R: dict = {}
    T, days, start, prods = S.T, S.days, S.start, S.prods
    cutoff = day_ts(start, T - 1, 86399)
    R["cutoff"] = cutoff
    rng = np.random.default_rng([W["seed"], 77])

    # ── employees / suppliers ──
    R["employees"] = [(e[0], e[1], e[2], e[3], _email(e[1])) for e in C.EMPLOYEES]
    R["suppliers"] = [(s[0], s[1], s[2], s[3], s[4], s[5], s[7], s[8]) for s in C.SUPPLIERS]

    # ── orders, items ──
    orders, items = [], []
    oinfo = {}
    for o in S.orders:
        lines = list(range(o.l0, o.l1))
        oinfo[o.oid] = o
        for li in lines:
            i = S.LP[li]
            p = prods[i]
            gross = S.LPRICE[li] * S.LQ[li]
            items.append((li + 1, o.oid, p.id, S.LQ[li], m(S.LPRICE[li]), r2(p.cost), m(S.LDISC[li]), m(gross - S.LDISC[li]), S.LV[li]))
    # ── shipments + events ──
    ships, events = [], []
    ship_of = {}
    sid = eid = 0
    for o in S.orders:
        if o.status in ("cancelled", "backordered"):
            continue
        sid += 1
        ship_of[o.oid] = sid
        c = S.cust[o.cust]
        if o.ship is None:      # ready, waiting at the dock
            promised = days[o.t] + dt.timedelta(days=1 + C.SLA[c["zone"]] + (3 if o.had_back else 0))
            ships.append((sid, o.oid, _default_carrier(S, o), None, promised, None, "pending", None, 0, None))
            rt = o.ready_t if o.ready_t is not None else o.t
            ets = day_ts(start, rt, (o.sec + 600) if rt == o.t else 9 * 3600)
            if ets <= cutoff:
                eid += 1
                events.append((eid, sid, ets, "created", "Bengaluru Fulfilment Centre", "Order packed list generated; awaiting dispatch"))
            o.ship_state = ("pending", None, None)
            continue
        sh = o.ship
        shipped_at = day_ts(start, sh["disp_t"], sh["ship_sec"])
        ft, rto, back = sh["final_t"], sh["rto_t"], sh["rto_back_t"]
        att_done = [a for a in sh["att"] if a <= T - 1]
        if ft is not None and ft <= T - 1:
            status, deliv = "delivered", day_ts(start, ft, sh["deliv_sec"])
        elif back is not None and back <= T - 1:
            status, deliv = "returned_to_origin", None
        elif rto is not None and rto <= T - 1:
            status, deliv = "failed", None
        else:
            status, deliv = "in_transit", None
        awb = f"{sh['prefix']}{7300000000 + o.oid * 7:010d}"
        ships.append((sid, o.oid, sh["carrier"], shipped_at, sh["promised"], deliv, status, r2(sh["cost"]), len(att_done), awb))
        o.ship_state = (status, deliv, shipped_at)

        def ev(ts, typ, loc, note):
            nonlocal eid
            if ts <= cutoff:
                eid += 1
                events.append((eid, sid, ts, typ, loc, note))
        ev(shipped_at, "picked_up", "Bengaluru Fulfilment Centre", f"Picked up by {sh['carrier']} (AWB {awb})")
        city = sh["city"]
        if sh["att"][0] - sh["disp_t"] >= 2 and (sh["zone"] == "remote" or sh["delay"] > 0):
            note = "Arrived at destination hub" if sh["delay"] == 0 else (
                "Held at hub: monsoon disruption on the line-haul" if days[sh["disp_t"]].month in (7, 8) else "Held at hub: volume backlog at the carrier sort centre")
            ev(day_ts(start, sh["disp_t"] + 1, 14 * 3600), "in_transit", f"{city} hub", note)
        reasons = ["Customer not available", "Address incomplete / not locatable", "Customer refused COD", "Premises locked"]
        for k, a in enumerate(sh["att"]):
            if ft is not None and a == ft:
                if k > 0:
                    ev(day_ts(start, a, 8 * 3600 + 1800), "out_for_delivery", f"{city} delivery centre", "Re-attempt scheduled")
                ev(day_ts(start, a, sh["deliv_sec"]), "delivered", city, "Delivered" if k == 0 else f"Delivered on attempt {k + 1}")
            else:
                why = reasons[(o.oid + k) % 4] if o.pay == "cod" else reasons[(o.oid + k) % 4 if (o.oid + k) % 4 != 2 else 0]
                ev(day_ts(start, a, 15 * 3600 + 600 * k), "delivery_attempt_failed", city, why)
        if rto is not None:
            ev(day_ts(start, rto, 11 * 3600), "rto_initiated", f"{city} delivery centre", "Return to origin after failed attempts")
            ev(day_ts(start, back, 12 * 3600), "rto_delivered", "Bengaluru Fulfilment Centre", "Returned to origin; restocked")
    R["shipments"], R["shipment_events"], R["ship_of"] = ships, events, ship_of

    # ── returns ──
    specs = sorted(S.return_specs, key=lambda r: (r["req_t"], r["req_sec"], r["o"].oid, r["li"]))
    rets, ret_by_order = [], defaultdict(list)
    for k, r in enumerate(specs, 1):
        o, li = r["o"], r["li"]
        lt = S.LPRICE[li] * S.LQ[li] - S.LDISC[li]
        req = day_ts(start, r["req_t"], r["req_sec"])
        rcv = day_ts(start, r["rcv_t"], 12 * 3600 + int(r["u"] * 4 * 3600))
        ref = day_ts(start, r["rcv_t"] + 1 + int(r["u"] * 30) % 3, 13 * 3600 + int(r["u"] * 5000))
        if rcv > cutoff:
            st, amt, rts = "requested", 0, None
        elif r["rejected"]:
            st, amt, rts = "rejected", 0, None
        elif ref <= cutoff:
            st, amt, rts = "refunded", lt, ref
        else:
            st, amt, rts = "received", lt, None
        r.update(id=k, status=st, amt=amt, refunded_at=rts, req_ts=req, rcv_ts=rcv)
        rets.append((k, o.oid, li + 1, prods[S.LP[li]].id, req, r["reason"], st, m(amt), rts))
        if st != "rejected":
            ret_by_order[o.oid].append(li)
    R["returns"], R["return_specs"] = rets, specs

    # ── final order status + rows ──
    for o in S.orders:
        if o.status in ("cancelled", "backordered", "placed"):
            o.final = o.status
        else:
            st = o.ship_state[0]
            if st == "delivered":
                rl = ret_by_order.get(o.oid, [])
                o.final = ("returned" if len(set(rl)) == (o.l1 - o.l0) else "partially_returned") if rl else "delivered"
            elif st in ("returned_to_origin", "failed"):
                o.final = "failed_delivery"
            else:
                o.final = "shipped"
        c = S.cust[o.cust]
        orders.append((o.oid, o.no, o.cust + 1, day_ts(start, o.t, o.sec), o.chan, o.final, (o.promo + 1) if o.promo is not None else None,
                       m(o.gross), m(o.disc), m(o.net), c["city"], c["state"], (S.camps[o.camp]["id"] if o.camp is not None else None),
                       m(o.fee), o.pay))
    R["orders"], R["order_items"] = orders, items

    # ── payments ──
    pays = []
    pref = defaultdict(int)

    def pay(oid, ts, kind, method, status, amt, fee=0, ret=None, why=None):
        pref[oid] += 1
        pays.append([ts, oid, kind, method, status, m(amt), r2(fee), ret, why,
                     f"{'PAY' if kind == 'charge' else 'RFD'}{oid:06d}-{pref[oid]}"])
    gw = lambda o, amt: 0 if o.method in ("cod", "bank_transfer") or o.chan == "marketplace" else round(amt * 0.02 / 100.0, 2)
    for o in S.orders:
        placed = day_ts(start, o.t, o.sec)
        amt = o.net + o.fee
        if o.pay == "prepaid":
            off = 25
            for k in range(o.fails):
                pay(o.oid, placed + dt.timedelta(seconds=off), "charge", o.method, "failed", amt, 0, None, o.fail_reasons[k])
                off += 55
            if o.wholesale:
                off = 2 * 3600
            ok_ts = placed + dt.timedelta(seconds=off)
            pay(o.oid, ok_ts, "charge", o.method, "succeeded", amt, gw(o, amt))
            if o.dup:
                pay(o.oid, ok_ts + dt.timedelta(seconds=40), "charge", o.method, "duplicate_reversed", amt, 0, None,
                    "Duplicate capture detected by gateway; auto-reversed")
            if o.final == "cancelled":
                cts = day_ts(start, o.cancel_t, 10 * 3600 + (o.oid * 37) % 7200)
                if cts <= cutoff:
                    pay(o.oid, max(cts, ok_ts + dt.timedelta(minutes=5)), "refund", o.method, "succeeded", amt)
            if o.ship is not None and o.ship_state[0] == "returned_to_origin":
                back = day_ts(start, o.ship["rto_back_t"], 16 * 3600)
                if back <= cutoff:
                    pay(o.oid, back, "refund", o.method, "succeeded", amt)
        else:  # COD: collected at delivery
            if o.ship is not None and o.ship_state[0] == "delivered":
                pay(o.oid, o.ship_state[1] + dt.timedelta(minutes=2), "charge", "cod", "succeeded", amt, 0)
    for r in specs:
        if r["status"] == "refunded":
            o = r["o"]
            meth = o.method if o.pay == "prepaid" else ("bank_transfer" if (o.oid % 3) else "upi")
            pay(o.oid, r["refunded_at"], "refund", meth, "succeeded", r["amt"], 0, r["id"])
    pays.sort(key=lambda x: (x[0], x[1], x[9]))
    R["payments"] = [(k, p[1], p[0], p[2], p[3], p[4], p[5], p[6], p[7], p[8], p[9]) for k, p in enumerate(pays, 1)]

    # ── purchase orders, snapshots, movements ──
    po_rows = []
    for po in S.pos:
        i = po["p"]
        p = prods[i]
        ordered = start + dt.timedelta(days=po["ord_t"])
        promised = start + dt.timedelta(days=po["promised_t"])
        recv = None
        if po["cancelled"]:
            st = "cancelled"
        elif po["recv_t"] <= T - 1:
            st, recv = "received", start + dt.timedelta(days=po["recv_t"])
        else:
            st = "in_transit" if po["recv_t"] - (T - 1) <= 4 else "open"
        note = po.get("note")
        if st == "cancelled":
            note = "Cancelled: supplier could not confirm fabric allocation; re-raised at the next planning run."
        elif recv is not None and not po["launch"]:
            dd = (recv - promised).days
            if po.get("forced"):
                note = f"Received {dd} days after the promised date. Supplier cited loom capacity diverted to another buyer."
            elif dd >= 6:
                why = {1: "Ikat yardage from the weaving cluster arrived late", 4: "Jamdani weaving backlog", 8: "Mirror-work embroiderers short-staffed",
                       9: "Pattachitra panels delayed by painters", 5: "Handloom cluster flooding"}.get(po["sup"], "Supplier reported fabric shortage")
                note = f"Received {dd} days late. {why}."
            elif dd > 0:
                note = f"Received {dd} days late."
            elif dd < 0:
                note = f"Received {-dd} days early."
        elif recv is None and st != "cancelled":
            if promised < S.W["as_of"]:
                note = f"Past promised date ({(S.W['as_of'] - promised).days} days); supplier chased."
            else:
                note = "Supplier confirmed production slot." if st == "open" else "Dispatched by supplier; in transit."
        if po["sup"] != p.sup0 and not po["launch"]:
            note = (note + " " if note else "") + f"Alternate supplier ({C.SUP[po['sup']][2]})."
        po_rows.append((po["id"], f"PO-{po['id']:04d}", po["sup"], p.id, po["qty"], r2(po["cost"]), ordered, promised, recv, st, note))
        po["status"], po["recv_date"], po["ordered"], po["promised"] = st, recv, ordered, promised
    R["purchase_orders"] = po_rows
    R["inventory_snapshots"] = [(days[t], prods[i].id, oh, rs, av, ib) for (t, i, oh, rs, av, ib) in S.snaps]
    mv = []
    for (i, t), q in S.sale_mv.items():
        mv.append((t, 19 * 3600 + i * 7, i, "sale", -q, f"DISPATCH-{days[t]:%Y%m%d}"))
    for (t, i, q, ref, pid) in S.rcpt_mv:
        mv.append((t, 11 * 3600 + (pid * 37) % 7200, i, "receipt", q, ref))
    for (i, t), q in S.ret_mv.items():
        mv.append((t, 15 * 3600 + 1800 + i * 7, i, "return", q, f"RETURNS-{days[t]:%Y%m%d}"))
    for (t, i, q, kind, ref) in S.adj_mv:
        mv.append((t, 20 * 3600 + (1800 if kind == "write_off" else 0) + i * 7, i, kind, q, f"{ref}-{days[t]:%Y%m%d}"))
    mv.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
    R["inventory_movements"] = [(k, prods[x[2]].id, day_ts(start, x[0], x[1]), x[3], x[4], x[5]) for k, x in enumerate(mv, 1)]

    # ── products / variants ──
    delivered_units = defaultdict(int)
    for o in S.orders:
        if o.final in ("delivered", "returned", "partially_returned"):
            for li in range(o.l0, o.l1):
                delivered_units[S.LP[li]] += S.LQ[li]
    prow = []
    for i, p in enumerate(prods):
        sup = S.sup_cur[i]
        lead = C.SUP[sup][7]
        rate = float(S.units_retail[i, max(0, T - 28):].sum()) / 28
        arch = S.archived[i] is not None
        rp = 0 if arch else int(math.ceil(rate * (lead + 3.5 + S.safety[i])))
        rq = 20 if arch else int(max(20, math.ceil(rate * 10 * S.cover_mult[i] / 5.0) * 5))
        life = "clearance" if arch else p.life
        rating = 4.3 + 0.25 * math.tanh(p.pop - 1) + float(rng.normal(0, 0.12))
        if i == S.qsku:
            rating -= 0.6
        rating = round(min(4.9, max(3.2, rating)), 1)
        reviews = int(delivered_units[i] * 0.09) + int(rng.integers(4, 60))
        prow.append((p.id, p.sku, p.name, p.cat, p.fabric, sup, r2(p.cost), r2(S.price[i]), p.launched, rp, rq, life,
                     p.sub, "men", p.season, p.desc, Decimal(str(rating)), reviews, "archived" if arch else "active", lead, r2(p.mrp)))
    R["products"] = prow
    R["product_variants"] = [(v[0], v[1], v[2], v[3], v[4], S.von[v[0]], S.archived[v[1] - 1] is None) for v in W["variants"]]

    # ── customers ──
    agg = defaultdict(lambda: [0, 0])
    for o in S.orders:
        if o.final != "cancelled":
            agg[o.cust][0] += 1
            agg[o.cust][1] += o.net
    crow = []
    for i, c in enumerate(S.cust):
        n, spend = agg[i]
        if c["wholesale"]:
            seg = "wholesale"
        elif n >= 5:
            seg = "loyal"
        elif n >= 2 or c["acq"] < start:
            seg = "repeat"
        else:
            seg = "new"
        sp = spend / 100.0
        tier = "none" if c["wholesale"] or sp < 4000 else ("silver" if sp < 10000 else ("gold" if sp < 20000 else "platinum"))
        crow.append((c["id"], c["code"], c["name"], c["city"], c["state"], seg, c["acq"], c["channel"], c["email"], tier))
    R["customers"] = crow

    # ── promotions / campaigns ──
    R["promotions"] = [(k + 1, p["code"], p["name"], p["start"], p["end"], Decimal(p["pct"]), p["scope"], p["owner"], p["why"], None)
                       for k, p in enumerate(S.promos)]
    pcode = {p["code"]: k + 1 for k, p in enumerate(S.promos)}
    spend = defaultdict(float)
    for (k, t, sp, im, cl) in S.camp_daily:
        spend[k] += sp
    crows = []
    for k, cp in enumerate(S.camps):
        bud = math.ceil(spend[k] * float(rng.uniform(1.02, 1.15)) / 1000.0) * 1000 if spend[k] else 1000
        notes = _camp_note(cp)
        crows.append((cp["id"], cp["code"], cp["name"], cp["channel"], cp["objective"], cp["audience"], cp["start"], cp["end"],
                      Decimal(bud), cp["owner"], pcode.get(cp["promo"]) if cp["promo"] else None, notes))
    R["marketing_campaigns"] = crows
    R["campaign_daily"] = sorted(((S.camps[k]["id"], days[t], r2(sp), im, cl) for (k, t, sp, im, cl) in S.camp_daily),
                                 key=lambda x: (x[0], x[1]))
    R["web_events"] = web_events(W, S, rng, cutoff)
    R["support_tickets"], R["tix"] = tickets(W, S, R, cutoff)
    R["expenses"] = expenses(W, S, R)
    return R


def _email(name: str) -> str:
    parts = "".join(c for c in name.lower() if c.isalpha() or c == " ").split()
    return f"{parts[0]}.{parts[-1]}@{C.STAFF_DOMAIN}"


def _default_carrier(S, o):
    w = [c[1] for c in C.CARRIERS]
    k = (o.oid * 2654435761) % 1000 / 1000.0
    acc = 0.0
    for c, x in zip(C.CARRIERS, w):
        acc += x
        if k < acc:
            return c[0]
    return C.CARRIERS[0][0]


def _camp_note(cp):
    if cp["channel"] == "influencer":
        return "Fictional creator partnership; fixed fee spread across the flight plus a creator discount code."
    if cp["mode"] == "claim":
        return "Last-touch attribution on warm traffic; much of this demand would have converted anyway."
    if cp["channel"] == "email":
        return "Sent to opted-in customers; spend = per-send platform cost."
    if cp["channel"] == "whatsapp":
        return "Opted-in WhatsApp broadcast; spend = per-message cost."
    return None


# ───────────────────────── web analytics ─────────────────────────
def web_events(W, S, rng, cutoff):
    start, days, prods, T = S.start, S.days, S.prods, S.T
    out = []
    rel_at = W["release_at"]
    camps = S.camps
    clicks_day = defaultdict(list)
    for (k, t, sp, im, cl) in S.camp_daily:
        clicks_day[t].append((k, cl))
    hour_w = np.array(C.HOUR_W, dtype=float)
    hour_w /= hour_w.sum()
    pop = np.array([p.pop for p in prods])

    def page_for(camp, cat=None):
        if camp is not None:
            return f"/lp/{camps[camp]['code'].lower()}"
        return "/" if cat is None else f"/collections/{slug(cat)}"

    def add(ts, sess, cust, typ, page, pid, camp, oid, dev):
        if ts > cutoff:
            return
        out.append([ts, sess, (cust + 1) if cust is not None else None, typ, page, pid, (camps[camp]["id"] if camp is not None else None),
                    oid, dev, rel_at(ts)[0]])

    queries = ["ikat shirt", "jamdani", "kurta", "linen shirt", "kalamkari", "handloom shirt", "block print", "festive kurta"]
    for o in S.orders:
        if o.chan not in ("web", "app"):
            continue
        placed = day_ts(start, o.t, o.sec)
        sess = f"S{o.oid:06d}"
        u = rng.random(6)
        s0 = placed - dt.timedelta(seconds=min(240 + int(u[0] * 1500), max(o.sec - 60, 1)))
        dev = o.device
        first_cat = prods[S.LP[o.l0]].cat
        add(s0, sess, o.cust, "page_view", page_for(o.camp, first_cat if u[1] < 0.5 else None), None, o.camp, None, dev)
        tt = s0 + dt.timedelta(seconds=20)
        if u[2] < 0.25:
            add(tt, sess, o.cust, "search", f"/search?q={queries[int(u[3] * len(queries))].replace(' ', '+')}", None, o.camp, None, dev)
            tt += dt.timedelta(seconds=15)
        for li in range(o.l0, o.l1):
            pr = prods[S.LP[li]]
            add(tt, sess, o.cust, "product_view", f"/products/{pr.sku.lower()}", pr.id, o.camp, None, dev)
            tt += dt.timedelta(seconds=40)
        add(tt, sess, o.cust, "add_to_cart", f"/products/{prods[S.LP[o.l0]].sku.lower()}", prods[S.LP[o.l0]].id, o.camp, None, dev)
        add(placed - dt.timedelta(seconds=min(90, max(o.sec - 30, 5))), sess, o.cust, "checkout_started", "/checkout", None, o.camp, None, dev)
        add(placed, sess, o.cust, "order_created", "/checkout/confirm", None, o.camp, o.oid, dev)
        if o.pay == "prepaid":
            off = 10
            for k in range(o.fails):
                add(placed + dt.timedelta(seconds=off), sess, o.cust, "payment_started", "/checkout/pay", None, o.camp, o.oid, dev)
                add(placed + dt.timedelta(seconds=25 + 55 * k), sess, o.cust, "payment_failed", "/checkout/pay", None, o.camp, o.oid, dev)
                off = 25 + 55 * k + 10
            add(placed + dt.timedelta(seconds=off), sess, o.cust, "payment_started", "/checkout/pay", None, o.camp, o.oid, dev)
    # non-converting sessions
    webapp_day = np.zeros(T)
    for o in S.orders:
        if o.chan in ("web", "app"):
            webapp_day[o.t] += 1
    n_ab = n_ct = n_br = 0

    def sess_time(t):
        h = int(rng.choice(24, p=hour_w))
        return day_ts(start, t, h * 3600 + int(rng.integers(0, 3600)))

    def pick_camp(t, p_camp=0.5):
        if rng.random() >= p_camp or not clicks_day.get(t):
            return None
        ks = clicks_day[t]
        w = np.array([c for _, c in ks], dtype=float)
        return ks[int(rng.choice(len(ks), p=w / w.sum()))][0]

    def pick_prod():
        return int(rng.choice(len(prods), p=pop / pop.sum()))

    acq_t = np.array([(c["acq"] - start).days for c in S.cust])

    def pick_cust(t=None):
        if rng.random() < 0.5:
            el = np.nonzero(acq_t <= (t if t is not None else T))[0]
            return int(el[int(rng.integers(0, len(el)))]) if len(el) else None
        return None

    for t in range(T):
        # checkout abandonment (normal friction)
        for _ in range(int(rng.poisson(0.30 * webapp_day[t]))):
            n_ab += 1
            ts, camp, i, cust = sess_time(t), pick_camp(t), pick_prod(), pick_cust(t)
            sess, dev = f"A{n_ab:06d}", ["mobile", "desktop", "tablet"][int(rng.choice(3, p=[.7, .26, .04]))]
            add(ts, sess, cust, "page_view", page_for(camp), None, camp, None, dev)
            add(ts + dt.timedelta(seconds=30), sess, cust, "product_view", f"/products/{prods[i].sku.lower()}", prods[i].id, camp, None, dev)
            add(ts + dt.timedelta(seconds=90), sess, cust, "add_to_cart", f"/products/{prods[i].sku.lower()}", prods[i].id, camp, None, dev)
            add(ts + dt.timedelta(seconds=150), sess, cust, "checkout_started", "/checkout", None, camp, None, dev)
            tt = ts + dt.timedelta(seconds=200)
            if rng.random() < 0.35:
                add(tt, sess, cust, "payment_started", "/checkout/pay", None, camp, None, dev)
                add(tt + dt.timedelta(seconds=30), sess, cust, "payment_failed", "/checkout/pay", None, camp, None, dev)
                tt += dt.timedelta(seconds=60)
            add(tt + dt.timedelta(seconds=600), sess, cust, "checkout_abandoned", "/checkout", None, camp, None, dev)
        for _ in range(int(rng.poisson(0.22 * webapp_day[t]))):
            n_ct += 1
            ts, camp, i, cust = sess_time(t), pick_camp(t), pick_prod(), pick_cust(t)
            sess, dev = f"C{n_ct:06d}", ["mobile", "desktop", "tablet"][int(rng.choice(3, p=[.7, .26, .04]))]
            add(ts, sess, cust, "page_view", page_for(camp, prods[i].cat), None, camp, None, dev)
            add(ts + dt.timedelta(seconds=35), sess, cust, "product_view", f"/products/{prods[i].sku.lower()}", prods[i].id, camp, None, dev)
            add(ts + dt.timedelta(seconds=80), sess, cust, "add_to_cart", f"/products/{prods[i].sku.lower()}", prods[i].id, camp, None, dev)
        for _ in range(int(rng.poisson(6.0 * S.W["scale"]))):
            n_br += 1
            ts, camp, i = sess_time(t), pick_camp(t, 0.6), pick_prod()
            sess = f"B{n_br:06d}"
            add(ts, sess, None, "page_view", page_for(camp), None, camp, None, "mobile")
            add(ts + dt.timedelta(seconds=25), sess, None, "product_view", f"/products/{prods[i].sku.lower()}", prods[i].id, camp, None, "mobile")
    # checkout lost to a release defect
    for k, (t, sec, cust, chan, camp, kind, rel) in enumerate(S.abandoned, 1):
        ts = day_ts(start, t, max(sec, 400))
        sess, dev = f"R{k:06d}", "mobile" if chan == "app" else "desktop"
        i = pick_prod()
        add(ts - dt.timedelta(seconds=300), sess, cust, "page_view", page_for(camp), None, camp, None, dev)
        add(ts - dt.timedelta(seconds=240), sess, cust, "product_view", f"/products/{prods[i].sku.lower()}", prods[i].id, camp, None, dev)
        add(ts - dt.timedelta(seconds=180), sess, cust, "add_to_cart", f"/products/{prods[i].sku.lower()}", prods[i].id, camp, None, dev)
        add(ts - dt.timedelta(seconds=90), sess, cust, "checkout_started", "/checkout", None, camp, None, dev)
        add(ts, sess, cust, "payment_started", "/checkout/pay", None, camp, None, dev)
        add(ts + dt.timedelta(seconds=20), sess, cust, "payment_failed", "/checkout/pay", None, camp, None, dev)
        add(ts + dt.timedelta(seconds=50), sess, cust, "payment_started", "/checkout/pay", None, camp, None, dev)
        add(ts + dt.timedelta(seconds=70), sess, cust, "payment_failed", "/checkout/pay", None, camp, None, dev)
        add(ts + dt.timedelta(seconds=700), sess, cust, "checkout_abandoned", "/checkout", None, camp, None, dev)
    # visits to out-of-stock product pages (demand that could not be served)
    for k, (t, sec, i, cust, camp) in enumerate(S.oos_sessions, 1):
        ts = day_ts(start, t, max(sec, 120))
        sess = f"O{k:06d}"
        add(ts - dt.timedelta(seconds=60), sess, cust, "page_view", page_for(camp, prods[i].cat), None, camp, None, "mobile")
        add(ts, sess, cust, "product_view", f"/products/{prods[i].sku.lower()}", prods[i].id, camp, None, "mobile")
    out.sort(key=lambda x: (x[0], x[1], x[3]))
    return [(k, *x) for k, x in enumerate(out, 1)]


# ───────────────────────── support tickets ─────────────────────────
DELIVERY_CATS = ("late_delivery", "order_tracking")


def tickets(W, S, R, cutoff):
    rng = np.random.default_rng([W["seed"], 4242])
    start, days, prods, T = S.start, S.days, S.prods, S.T
    tix = []

    def add(ts, o, cust, cat, prio, summary, root, carrier=None, chans=("email", "chat", "phone", "whatsapp", "instagram")):
        if ts > cutoff:
            return
        if o is not None and ts < day_ts(start, o.t, o.sec):
            ts = day_ts(start, o.t, o.sec) + dt.timedelta(minutes=30)
        tix.append(dict(ts=ts, o=o, cust=cust, cat=cat, prio=prio, summary=summary, root=root, carrier=carrier,
                        chan=chans[int(rng.integers(len(chans)))]))

    for o in S.orders:
        sh = o.ship
        first = prods[S.LP[o.l0]]
        placed = day_ts(start, o.t, o.sec)
        if sh is not None:
            ft = sh["final_t"]
            prom_ts = dt.datetime(sh["promised"].year, sh["promised"].month, sh["promised"].day, 20, 0, tzinfo=C.IST)
            if ft is not None and ft <= T - 1:
                late = (days[ft] - sh["promised"]).days
                if late > 0 and rng.random() < 0.20 + 0.05 * min(late, 5):
                    add(prom_ts + dt.timedelta(hours=float(rng.uniform(2, 20))), o, o.cust, "late_delivery", "high" if late >= 4 else "normal",
                        f"Order {o.no} ({first.name}) was promised by {sh['promised']:%d %b} and is {late} day(s) late with {sh['carrier']}.",
                        "courier_delay", sh["carrier"])
                elif rng.random() < 0.035:
                    add(day_ts(start, sh["disp_t"] + 1, 11 * 3600) + dt.timedelta(hours=float(rng.uniform(0, 30))), o, o.cust, "order_tracking", "low",
                        f"Customer asked for the tracking link for {o.no}; AWB not updating on the {sh['carrier']} site.", "tracking_sync_lag", sh["carrier"])
                if ft <= T - 1 and rng.random() < 0.012:
                    add(day_ts(start, ft, 20 * 3600) + dt.timedelta(hours=float(rng.uniform(1, 48))), o, o.cust, "positive_feedback", "low",
                        f"Customer wrote in to say the {first.name} fit and fabric were excellent (order {o.no}).", "none")
            elif ft is None or ft > T - 1:
                if sh["promised"] < S.W["as_of"] and rng.random() < 0.25:
                    add(prom_ts + dt.timedelta(hours=float(rng.uniform(1, 30))), o, o.cust, "order_tracking", "high",
                        f"Order {o.no} is past its promised date ({sh['promised']:%d %b}) and still in transit with {sh['carrier']}.",
                        "courier_delay", sh["carrier"])
            if sh["fails"] >= 1 and sh["att"][0] <= T - 1 and rng.random() < (0.75 if sh["rto_t"] else 0.30):
                add(day_ts(start, sh["att"][0], 17 * 3600) + dt.timedelta(hours=float(rng.uniform(1, 20))), o, o.cust, "complaint",
                    "urgent" if sh["rto_t"] else "high",
                    (f"{sh['carrier']} failed delivery of {o.no} repeatedly and is returning it; customer is upset and wants a re-dispatch or refund."
                     if sh["rto_t"] else f"{sh['carrier']} marked {o.no} as undeliverable although the customer says they were home."),
                    "carrier_failed_attempt", sh["carrier"])
        if o.had_back:
            end = o.ready_t if o.ready_t is not None else (o.cancel_t if o.final == "cancelled" else T - 1)
            wait = (end or T - 1) - o.t
            if wait >= 4 and rng.random() < 0.25 + 0.02 * min(wait, 15):
                bl = next((prods[S.LP[li]] for li in range(o.l0, o.l1) if S.LS[li] in (L_BACK, L_CANC) or True), first)
                add(day_ts(start, o.t + min(wait, 5), 11 * 3600) + dt.timedelta(hours=float(rng.uniform(0, 24))), o, o.cust, "product_availability",
                    "high" if wait >= 10 else "normal",
                    f"Order {o.no} is waiting on {bl.name} ({bl.sku}) which is out of stock in the ordered size; customer wants a firm date.",
                    "stockout")
        if o.final == "cancelled" and o.pay == "prepaid" and rng.random() < 0.35:
            add(day_ts(start, o.cancel_t, 15 * 3600) + dt.timedelta(hours=float(rng.uniform(4, 60))), o, o.cust, "refunds", "normal",
                f"Customer asks when the refund for cancelled order {o.no} will be credited.", "refund_processing_lag")
        if o.dup and rng.random() < 0.9:
            add(placed + dt.timedelta(hours=float(rng.uniform(0.5, 12))), o, o.cust, "payment_problem", "high",
                f"Customer was charged twice for {o.no}; second capture shows as reversed but the bank statement shows both.", "duplicate_capture")
        elif o.fails >= 1 and rng.random() < (0.30 if "gateway_error" in o.fail_reasons else 0.04):
            add(placed + dt.timedelta(minutes=float(rng.uniform(10, 300))), o, o.cust, "payment_problem", "normal",
                f"Payment failed {o.fails} time(s) before going through on {o.no} ({', '.join(o.fail_reasons)}).",
                "payment_gateway_release_bug" if "gateway_error" in o.fail_reasons and o.release == "r2026.09.08" else "payment_declined")
    # returns-driven tickets
    for r in R["return_specs"]:
        o = r["o"]
        pr = prods[S.LP[r["li"]]]
        size = S.vsize[S.LV[r["li"]]]
        req = r["req_ts"]
        if r["defect"] and rng.random() < 0.7:
            add(req + dt.timedelta(hours=float(rng.uniform(0, 10))), o, o.cust, "product_quality", "high",
                f"{pr.name} ({pr.sku}) size {size} from {o.no}: shoulders and chest much tighter than the size chart; customer says it fits like an L.",
                "batch_fit_defect")
        elif r["reason"] == "quality" and rng.random() < 0.5:
            add(req + dt.timedelta(hours=float(rng.uniform(0, 12))), o, o.cust, "product_quality", "high",
                f"Quality complaint on {pr.name} ({pr.sku}) from {o.no}: {['loose threads at the placket', 'colour bled in the first wash', 'uneven weave on the sleeve', 'button came off'][int(rng.integers(4))]}.",
                "supplier_quality")
        elif r["reason"] == "size_issue" and rng.random() < 0.30:
            add(req + dt.timedelta(hours=float(rng.uniform(0, 20))), o, o.cust, "size_exchange", "low",
                f"Wants to exchange {pr.name} size {size} for another size (order {o.no}).", "size_chart_mismatch")
        elif r["reason"] == "damaged_in_transit" and rng.random() < 0.6:
            add(req + dt.timedelta(hours=float(rng.uniform(0, 12))), o, o.cust, "complaint", "high",
                f"{pr.name} arrived with a torn mailer and a stained sleeve (order {o.no}).", "packaging_damage")
        elif rng.random() < 0.18:
            add(req + dt.timedelta(hours=float(rng.uniform(1, 30))), o, o.cust, "returns", "low",
                f"Customer asks when the return pickup for {pr.name} (order {o.no}) will happen.", "reverse_pickup_scheduling")
        if r["status"] == "received" and r["rcv_t"] + 4 < T and rng.random() < 0.5:
            add(day_ts(start, r["rcv_t"] + 4, 10 * 3600), o, o.cust, "refunds", "normal",
                f"Refund for return #{r['id']} (order {o.no}) not received four days after the warehouse received the parcel.",
                "refund_processing_lag")
    # out-of-stock enquiries from known customers
    for (t, sec, i, cust, camp) in S.oos_sessions:
        if cust is not None and rng.random() < 0.10:
            pr = prods[i]
            add(day_ts(start, t, sec) + dt.timedelta(hours=float(rng.uniform(0.2, 6))), None, cust, "product_availability", "low",
                f"Customer asks when {pr.name} ({pr.sku}) will be back in their size.", "stockout")
    # website problems during the bad release
    for (t, sec, cust, chan, camp, kind, rel) in S.abandoned:
        if cust is not None and rng.random() < 0.35:
            add(day_ts(start, t, sec) + dt.timedelta(minutes=float(rng.uniform(5, 240))), None, cust, "website_issue", "high",
                f"Checkout kept failing at the payment step ({chan}); customer gave up and asks if the site is down.", "payment_gateway_release_bug")
    for t in range(T):
        if rng.random() < 0.06:
            el = [k for k, c in enumerate(S.cust) if c["acq"] <= days[t]]
            cust = el[int(rng.integers(len(el)))]
            add(day_ts(start, t, int(rng.integers(9 * 3600, 22 * 3600))), None, cust, "website_issue", "low",
                ["Product images not loading on the app.", "Size guide link broken on a product page.", "OTP for login not received."][int(rng.integers(3))],
                "site_bug")
    tix.sort(key=lambda x: (x["ts"], x["o"].oid if x["o"] else 0, x["cat"]))
    # staffing: tickets per agent drives first-response time
    per_day = defaultdict(int)
    for x in tix:
        per_day[x["ts"].date()] += 1
    rows = []
    esc_dept = {"late_delivery": "Delivery", "order_tracking": "Delivery", "complaint": "Delivery", "refunds": "Finance",
                "payment_problem": "Finance", "website_issue": "Website Operations", "product_availability": "Inventory",
                "product_quality": "Procurement", "size_exchange": "Warehouse", "returns": "Warehouse", "positive_feedback": "Customer Support"}
    for k, x in enumerate(tix, 1):
        dday = x["ts"].date()
        agents = [a for a in C.SUPPORT_AGENTS if C.EMP[a][5] is None or C.EMP[a][5] <= dday]
        load = per_day[dday] / len(agents)
        frt_h = float(rng.exponential(0.8 + 1.6 * max(0.0, load - 1.4))) + 0.1
        hour = x["ts"].hour
        if hour >= 21 or hour < 8:
            frt_h += (9 - hour) % 24 if hour < 8 else (24 - hour + 9)
        first = x["ts"] + dt.timedelta(hours=frt_h)
        res_h = frt_h + float(rng.uniform(2, 50)) * (1.7 if x["prio"] in ("urgent", "high") else 1.0)
        status, rts = "resolved", x["ts"] + dt.timedelta(hours=res_h)
        dept, assignee = "Customer Support", agents[int(rng.integers(len(agents)))]
        escal = (x["prio"] == "urgent" and rng.random() < 0.6) or (x["prio"] == "high" and rng.random() < 0.12)
        if escal:
            dept = esc_dept.get(x["cat"], "Customer Support")
            pool = [e for e in C.EMP_BY_DEPT[dept] if e != C.DEPT_HEAD[dept]] or C.EMP_BY_DEPT[dept]
            assignee = pool[int(rng.integers(len(pool)))]
            status, rts = "escalated", None
            age, u = (cutoff - x["ts"]).days, rng.random()
            # Most escalations close within ~10 days; none stays open beyond a month (the draw is unchanged, so other rows are too).
            if (age > 10 and u < 0.75) or age > 30:
                status, rts = "resolved", x["ts"] + dt.timedelta(hours=float(rng.uniform(30, 160)))
        if rts is not None and rts > cutoff:
            status, rts = ("escalated" if escal else "open"), None
        if first > cutoff:
            first = None
        if rts is not None and first is not None and first > rts:
            first = x["ts"] + (rts - x["ts"]) / 2
        csat = None
        if status == "resolved" and rng.random() < 0.6:
            base = 4.5 - (0.9 if x["cat"] in ("late_delivery", "complaint", "product_quality", "website_issue") else 0.0) \
                - (0.6 if frt_h > 8 else 0.0) - (0.5 if (rts - x["ts"]).total_seconds() > 72 * 3600 else 0.0) + (0.4 if x["cat"] == "positive_feedback" else 0)
            csat = int(min(5, max(1, round(base + float(rng.normal(0, 0.7))))))
        note = None
        if status == "resolved":
            note = {"late_delivery": "Apologised, shared live tracking and refunded the shipping fee where charged.",
                    "order_tracking": "Shared carrier tracking; parcel located.", "complaint": "Escalated to the courier; re-dispatch or refund arranged.",
                    "product_quality": "Return approved; batch flagged to supplier quality.", "size_exchange": "Exchange guidance shared; return raised.",
                    "returns": "Pickup scheduled.", "refunds": "Refund status confirmed with finance.", "payment_problem": "Gateway reference verified; reversal confirmed.",
                    "website_issue": "Logged with website team; workaround shared.", "product_availability": "Shared restock estimate from inventory planning.",
                    "positive_feedback": "Thanked the customer; shared with the product team."}.get(x["cat"])
        x.update(id=k, status=status, resolved=rts, first=first, dept=dept, assignee=assignee, csat=csat, frt_h=frt_h)
        rows.append((k, x["cust"] + 1, x["o"].oid if x["o"] else None, x["ts"], x["chan"], x["cat"], x["prio"], status, rts, x["summary"],
                     dept, assignee, first, csat, x["root"], note, x["carrier"]))
    return rows, tix


# ───────────────────────── operating expenses ─────────────────────────
def expenses(W, S, R):
    rng = np.random.default_rng([W["seed"], 9090])
    start, as_of, days, T = S.start, W["as_of"], S.days, S.T
    rows = []
    emult = getattr(S, "expense_mult", {})
    pack_dec = next((x for x in S.decisions if x["tmpl"] == "packaging"), None)
    pack_from = pack_dec["params"]["from"] if pack_dec else None
    soft_dec = next((x for x in S.decisions if x["tmpl"] == "software"), None)
    soft_from = soft_dec["params"]["from"] if soft_dec else None

    def add(d, cat, dept, vendor, amt, desc):
        if start <= d <= as_of and amt > 0:
            rows.append((d, cat, dept, vendor, r2(amt), desc))

    def mult(kind, d):
        x = emult.get(kind)
        return x[1] if x and (d - start).days >= x[0] else 1.0
    orders_day = np.zeros(T)
    disp_day = np.array(S.disp_count, dtype=float)
    for o in S.orders:
        orders_day[o.t] += 1
    months = []
    d = D(start.year, start.month, 1)
    while d <= as_of:
        months.append(d)
        d = D(d.year + (d.month == 12), d.month % 12 + 1, 1)
    for mth in months:
        nm = D(mth.year + (mth.month == 12), mth.month % 12 + 1, 1)
        eom = nm - dt.timedelta(days=1)
        if eom <= as_of:
            for e in C.EMPLOYEES:
                joined = e[5]
                if joined and joined > eom:
                    continue
                frac = 1.0 if not joined or joined <= mth else (eom - joined).days / (eom - mth).days
                add(eom, "salaries", e[3], "Payroll", e[4] * frac, f"{mth:%B %Y} salary: {e[2]}")
                add(eom, "other", e[3], "Employee reimbursements", 1200 + float(rng.integers(0, 900)), f"{mth:%B %Y} phone and internet allowance: {e[1]}")
        first = max(mth, start)
        add(first, "warehouse", "Warehouse", "Whitefield Logistics Park LLP", 120000, f"{mth:%B %Y} warehouse rent (Bengaluru fulfilment centre)")
        add(first, "office", "Management", "Indiranagar Workspace Pvt Ltd", 60000, f"{mth:%B %Y} office rent")
        for vendor, amt, dept in (("Storefront platform subscription", 42000, "Website Operations"), ("Helpdesk suite", 18500, "Customer Support"),
                                  ("Email and WhatsApp messaging platform", 26000, "Marketing"), ("Cloud hosting", 31000, "Website Operations"),
                                  ("Analytics tool", 14000, "Marketing"), ("Accounting software", 6500, "Finance"),
                                  ("Inventory management software", 12000, "Inventory"), ("Design tools", 7800, "Website Operations")):
            f = 1.0
            if soft_from and first >= soft_from and vendor in ("Helpdesk suite", "Email and WhatsApp messaging platform", "Analytics tool"):
                f = 0.82
            add(first + dt.timedelta(days=4), "software", dept, vendor, amt * f, f"{mth:%B %Y} subscription")
        for vendor, base, dept in (("BESCOM electricity", 48000, "Warehouse"), ("Office electricity", 16000, "Management"), ("Broadband and telephony", 9500, "Management")):
            add(first + dt.timedelta(days=11), "utilities", dept, vendor, base * mult("utilities", first + dt.timedelta(days=11)) * float(rng.uniform(0.9, 1.15)), f"{mth:%B %Y} {vendor.lower()}")
        add(first + dt.timedelta(days=14), "professional_fees", "Finance", "Statutory auditors (CA firm)", 45000, f"{mth:%B %Y} accounting and GST compliance retainer")
        add(first + dt.timedelta(days=15), "professional_fees", "Management", "Legal counsel", 22000 + float(rng.integers(0, 15000)), f"{mth:%B %Y} legal retainer")
        add(first + dt.timedelta(days=18), "other", "Management", "Insurance (stock and premises)", 21000, f"{mth:%B %Y} insurance premium")
    for t in range(T):
        d = days[t]
        n = orders_day[t]
        per = 38.0 if not (pack_from and d >= pack_from) else 33.5
        add(d, "packaging", "Warehouse", C.SUP[29][2] if (pack_from and d >= pack_from) else C.SUP[26][2], per * n + 150, f"Mailers, tissue and tags for {int(n)} orders")
        add(d, "warehouse", "Warehouse", "Warehouse consumables (petty cash)", 400 + 6 * disp_day[t] + float(rng.integers(0, 300)), "Tape, labels, printer rolls")
        lab = 0.0 if t < (D(2026, 10, 3) - start).days else 8 * 850.0
        add(d, "salaries", "Warehouse", "Casual labour (daily wages)", 2 * 750 + lab, "Daily-wage loaders" + (" and festive temporary packers" if lab else ""))
        if d.weekday() < 5:
            add(d, "office", "Management", "Pantry and housekeeping", 900 + float(rng.integers(0, 600)), "Office pantry and housekeeping")
        if d.weekday() == 2 and rng.random() < 0.7:
            add(d, "travel", ["Procurement", "Sales", "Management"][int(rng.integers(3))], "Travel desk", 6000 + float(rng.integers(0, 22000)),
                ["Supplier visit to the weaving cluster", "Wholesale buyer meeting", "Trade fair visit"][int(rng.integers(3))])
        if d.weekday() == 4 and rng.random() < 0.6:
            add(d, "photography", "Marketing", "Freelance photographer", (18000 + float(rng.integers(0, 22000))) * mult("photography", d),
                "Product and lookbook shoot")
        add(d, "other", "Delivery", "Fuel and local conveyance", 350 + float(rng.integers(0, 500)), "Local runs for RTO collection and courier hub visits")
        add(d, "warehouse", "Warehouse", "Returns processing consumables", 150 + 4 * disp_day[t] * 0.1 + float(rng.integers(0, 120)), "Re-bagging and relabelling returned stock")
        if d.weekday() == 4:
            for dept in C.DEPARTMENTS:
                add(d, "other", dept, "Team meals and sundries", 800 + float(rng.integers(0, 2200)), f"{dept} weekly team expenses")
        if rng.random() < 0.05:
            add(d, "other", "Warehouse", "Facility maintenance", 2500 + float(rng.integers(0, 9000)), "Repairs and maintenance")
    for mth in months:
        add(max(mth, start) + dt.timedelta(days=8), "packaging", "Warehouse", C.SUP[27][2], 32000, "Corrugated shipper cartons (bulk)")
        add(max(mth, start) + dt.timedelta(days=9), "packaging", "Warehouse", C.SUP[28][2], 14000, "Swing tags and care labels (bulk)")
    rows.sort(key=lambda x: (x[0], x[1], x[3], x[5]))
    return [(k, *r) for k, r in enumerate(rows, 1)]
