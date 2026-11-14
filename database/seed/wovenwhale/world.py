"""World construction: catalogue, variants, customer base, campaigns plan and demand calendars."""
from __future__ import annotations

import datetime as dt
import math

import numpy as np

from . import config as C

D = C.D


def day_ts(start: dt.date, t: int, sec: float) -> dt.datetime:
    d = start + dt.timedelta(days=int(t))
    return dt.datetime(d.year, d.month, d.day, tzinfo=C.IST) + dt.timedelta(seconds=int(sec))


def lin(d: dt.date, d0: dt.date, d1: dt.date, v0: float, v1: float) -> float:
    if d <= d0:
        return v0
    if d >= d1:
        return v1
    return v0 + (v1 - v0) * (d - d0).days / max(1, (d1 - d0).days)


def season_overall(d: dt.date) -> float:
    """Store-wide demand seasonality (monsoon dip, festive ramp, Diwali peak, post-Diwali lull)."""
    if d < D(2026, 7, 13):
        s = 1.0 if d < D(2026, 6, 1) else (0.97 if d < D(2026, 7, 1) else 1.03)
    elif d < D(2026, 8, 9):
        s = lin(d, D(2026, 7, 13), D(2026, 8, 9), 1.03, 0.62)
    elif d < D(2026, 8, 20):
        s = 0.68
    elif d < D(2026, 9, 5):
        s = lin(d, D(2026, 8, 20), D(2026, 9, 5), 0.78, 0.95)
    elif d < D(2026, 10, 1):
        s = 0.96 + (0.08 if D(2026, 9, 12) <= d <= D(2026, 9, 15) else 0.0)
    elif d < D(2026, 10, 11):
        s = lin(d, D(2026, 10, 1), D(2026, 10, 10), 1.02, 1.25)
    elif d <= D(2026, 10, 20):
        s = 1.42
    elif d < D(2026, 11, 8):
        s = lin(d, D(2026, 10, 21), D(2026, 11, 5), 1.25, 1.85)
    elif d == D(2026, 11, 8):
        s = 1.15
    else:
        s = 0.92
    return s


def festive_index(d: dt.date) -> float:
    if D(2026, 8, 22) <= d <= D(2026, 8, 28):
        return 0.5
    if D(2026, 10, 1) <= d < D(2026, 10, 11):
        return lin(d, D(2026, 10, 1), D(2026, 10, 10), 0.3, 1.0)
    if D(2026, 10, 11) <= d <= D(2026, 10, 20):
        return 1.2
    if D(2026, 10, 21) <= d <= D(2026, 11, 8):
        return lin(d, D(2026, 10, 21), D(2026, 11, 6), 0.8, 1.4)
    return 0.0


def cat_season(cat: str, d: dt.date) -> float:
    if cat == "Linen Shirts":
        m = {5: 1.55, 6: 1.30, 7: 0.80, 8: 0.58, 9: 0.55, 10: 0.50, 11: 0.45}.get(d.month, 0.5)
        return m
    if cat == "Kurtas":
        return 0.85 + 1.0 * festive_index(d)
    if cat == "Jamdani Shirts":
        return 1.0 + 0.5 * festive_index(d)
    return 1.0


WEEKDAY = {0: 0.94, 1: 0.92, 2: 0.95, 3: 0.98, 4: 1.03, 5: 1.12, 6: 1.16}


class Prod:
    __slots__ = ("id", "sku", "name", "cat", "sub", "style", "fabric", "colour", "sup", "sup0", "cost", "price", "mrp",
                 "season", "launched", "life", "pop", "sizes", "vids", "curve", "status", "elastic", "desc", "init_cover")


def build_world(seed: int, start: dt.date, as_of: dt.date, scale: float) -> dict:
    ss = np.random.SeedSequence(seed)
    r_cat, r_cust, r_misc = [np.random.default_rng(s) for s in ss.spawn(3)]
    T = (as_of - start).days + 1
    days = [start + dt.timedelta(days=i) for i in range(T)]

    # ── products and variants ──
    prods: list[Prod] = []
    used = set()
    pid = vid = 0
    variants = []
    sizes_left = {5: 15, 4: 29, 3: 13, 41: 7}   # 64 products -> 258 variants
    size_bag = []
    for k, n in sizes_left.items():
        size_bag += [k] * n
    size_bag = [size_bag[i] for i in r_cat.permutation(len(size_bag))]
    for cat, subs, styles, fabric, n, splits, lo, hi, season, pre, code in C.CATALOG:
        sup_list = []
        for scode, cnt in splits:
            sup_list += [C.SUP_BY_CODE[scode]] * cnt
        for k in range(n):
            pid += 1
            p = Prod()
            p.id = pid
            p.sku = f"{pre}-{code}-{k + 1:03d}"
            p.cat, p.fabric, p.season = cat, fabric, season
            p.sub = subs[int(r_cat.integers(len(subs)))]
            p.style = styles[int(r_cat.integers(len(styles)))]
            for _ in range(60):
                col = C.COLOURS[int(r_cat.integers(len(C.COLOURS)))]
                noun = "Kurta" if cat == "Kurtas" else "Shirt"
                if cat == "Kurtas":
                    nm = f"{col} {p.sub} {p.style}"
                else:
                    nm = f"{col} {p.sub} {p.style} {noun}"
                if nm not in used:
                    break
            if p.sku == C.HERO_SKU:
                col, p.sub, p.style = "Indigo", "Ikat", "Band-Collar"
                nm = "Indigo Ikat Band-Collar Shirt"
            if p.sku == C.QUALITY_SKU:
                col, p.style = "Rust", "Camp-Collar"
                nm = "Rust Kalamkari Camp-Collar Shirt"
            if p.sku in C.PREMIUM_SKUS:
                p.style = "Heritage"
                nm = f"{col} Jamdani Heritage Shirt"
            used.add(nm)
            p.name, p.colour = nm, col
            p.sup = p.sup0 = sup_list[k]
            price = float(int(r_cat.integers(lo, hi + 1)) // 100 * 100 + 99)
            price = min(max(price, float(lo)), float(hi))
            if p.sku in C.PREMIUM_SKUS:
                price = C.PREMIUM_SKUS[p.sku]
            if p.sku == C.HERO_SKU:
                price = 1299.0
            p.price = price
            disc = float(r_cat.uniform(0.18, 0.45))
            p.mrp = float(math.ceil(price / (1 - disc) / 100) * 100 - 1)
            p.cost = round(price * float(r_cat.uniform(0.38, 0.50)), 2)
            if p.sku == C.HERO_SKU:
                p.cost = 548.0
            p.launched = C.LAUNCHES.get(p.sku) or (D(2024, 1, 1) + dt.timedelta(days=int(r_cat.integers(0, 820))))
            p.life = "seasonal" if season == "summer" else ("new" if p.sku in C.LAUNCHES else "core")
            pop = float(np.exp(r_cat.normal(0, 0.55)))
            p.pop = min(pop, 3.0)
            prof = size_bag[pid - 1] if pid - 1 < len(size_bag) else 4
            p.sizes = list(C.SIZE_PROFILES[prof])
            cw = np.array([C.SIZE_CURVE[s] for s in p.sizes])
            p.curve = cw / cw.sum()
            p.status = "active"
            p.elastic = float(r_cat.uniform(-2.6, -0.5))
            p.vids = []
            p.init_cover = float(r_cat.uniform(22, 40))
            for s in p.sizes:
                vid += 1
                p.vids.append(vid)
                variants.append([vid, p.id, f"{p.sku}-{s}", s, col])
            prods.append(p)
    by_sku = {p.sku: p for p in prods}
    # demand anchors
    by_sku[C.HERO_SKU].pop = 3.6
    by_sku[C.HERO2_SKU].pop = 2.0
    q = by_sku[C.QUALITY_SKU]
    q.pop = 2.8
    qc = np.array([{"S": 0.08, "M": 0.22, "L": 0.30, "XL": 0.28, "XXL": 0.12}[z] for z in q.sizes])
    q.curve = qc / qc.sum()
    for p in prods:
        if p.cat == "Linen Shirts":
            p.init_cover = float(r_cat.uniform(120, 160))   # bought heavily for summer
        if p.sku in C.PREMIUM_SKUS:
            p.pop = 0.35
    for p in prods:
        p.desc = (f"{p.name}: {p.fabric} {p.sub.lower()} {'kurta' if p.cat == 'Kurtas' else 'shirt'}, "
                  f"{p.style.lower()} cut, colour {p.colour.lower()}. Handwoven yardage, finished by {C.SUP[p.sup][2]}.")

    # ── customers (base acquired before the window) ──
    cw = np.array([c[3] for c in C.CITIES], dtype=float)
    cw /= cw.sum()
    n0 = max(40, int(round(1150 * scale)))
    cust = []
    for i in range(n0):
        cust.append(new_customer(r_cust, len(cust) + 1, None, cw, start, pre=True))
    # wholesale accounts
    WH = [("Kora Boutique", "Kochi", "Kerala"), ("Loom & Co Menswear", "Pune", "Maharashtra"), ("Tantu Multi-brand Store", "Hyderabad", "Telangana"),
          ("Sootradhar Concept Store", "Ahmedabad", "Gujarat"), ("Indigo Lane Boutique", "Bengaluru", "Karnataka"), ("Charkha Retail", "Jaipur", "Rajasthan")]
    wh_ids = []
    for nm, city, state in WH:
        cid = len(cust) + 1
        acq = D(2025, 1, 10) + dt.timedelta(days=int(r_cust.integers(0, 400)))
        cust.append(dict(id=cid, code=f"WWC-{cid:05d}", name=nm, city=city, state=state, zone=_zone(city), acq=acq,
                         channel="referral", pref="wholesale", lam=0.0, disc=False, hiret=False, wholesale=True,
                         email=f"c{cid:05d}@{C.CUSTOMER_DOMAIN}"))
        wh_ids.append(cid - 1)
    W = dict(seed=seed, start=start, as_of=as_of, T=T, days=days, prods=prods, by_sku=by_sku, variants=variants,
             cust=cust, wh_ids=wh_ids, city_w=cw, scale=scale, r_cust=r_cust, r_misc=r_misc, ss=ss)
    W["season"] = np.array([season_overall(d) * WEEKDAY[d.weekday()] * (1.07 if d.day <= 3 else 1.0) for d in days])
    W["cat_season"] = {c[0]: np.array([cat_season(c[0], d) for d in days]) for c in C.CATALOG}
    W["release_at"] = release_lookup
    return W


def _zone(city: str) -> str:
    for c in C.CITIES:
        if c[0] == city:
            return c[2]
    return "tier2"


def new_customer(rng, cid: int, day: dt.date | None, cw, start: dt.date, pre: bool = False, channel: str | None = None,
                 pref: str | None = None) -> dict:
    cc = C.CITIES[int(rng.choice(len(C.CITIES), p=cw))]
    name = f"{C.FIRST[int(rng.integers(len(C.FIRST)))]} {C.LAST[int(rng.integers(len(C.LAST)))]}"
    if pre:
        acq = D(2024, 1, 15) + dt.timedelta(days=int(rng.integers(0, (start - D(2024, 1, 15)).days)))
        channel = ["instagram", "google", "direct", "whatsapp", "referral", "facebook", "marketplace"][
            int(rng.choice(7, p=[.27, .2, .17, .07, .1, .09, .1]))]
        # propensity: heavy tail; recent acquisitions are more active
        recency = (acq - D(2024, 1, 15)).days / max(1, (start - D(2024, 1, 15)).days)
        lam = float(np.exp(rng.normal(-4.35, 0.95))) * (0.55 + 0.9 * recency)
    else:
        acq = day
        lam = float(np.exp(rng.normal(-4.75, 0.9)))
    if pref is None:
        pref = "marketplace" if channel == "marketplace" else ["web", "app"][int(rng.random() < 0.38)]
    u = rng.random(2)
    return dict(id=cid, code=f"WWC-{cid:05d}", name=name, city=cc[0], state=cc[1], zone=cc[2], acq=acq, channel=channel,
                pref=pref, lam=min(lam, 0.12), disc=bool(u[0] < 0.25), hiret=bool(u[1] < 0.07), wholesale=False,
                email=f"c{cid:05d}@{C.CUSTOMER_DOMAIN}")


def release_lookup(ts: dt.datetime) -> tuple[str, float, float]:
    cur = C.RELEASES[0]
    for r in C.RELEASES:
        if r[1] <= ts:
            cur = r
    return cur[0], cur[2], cur[3]


def build_campaigns(W) -> list[dict]:
    """Campaign master rows (budgets are filled in after the simulation from actual spend)."""
    start, as_of = W["start"], W["as_of"]
    out = []
    months = []
    d = D(start.year, start.month, 1)
    while d <= as_of:
        months.append(d)
        d = D(d.year + (d.month == 12), d.month % 12 + 1, 1)
    owners = {"paid_search": 10, "instagram": 11, "influencer": 11, "retargeting": 10, "marketplace": 14, "organic_search": 13,
              "email": 12, "whatsapp": 12}
    for fam in C.FAMILIES:
        code, name, ch, spend, cpc, cvr, newsh, mode, claim, focus, growth, fstart = fam
        for m in months:
            nm = D(m.year + (m.month == 12), m.month % 12 + 1, 1) - dt.timedelta(days=1)
            s, e = max(m, start, fstart or start), min(nm, as_of)
            if s > e:
                continue
            out.append(dict(code=f"{code}-{m:%y%m}", family=code, name=f"{name} - {m:%b %Y}", channel=ch, start=s, end=e,
                            spend=spend, cpc=cpc, cvr=cvr, new=newsh, mode=mode, claim=claim, focus=focus, growth=growth,
                            promo=None, objective={"claim": "Capture existing demand at low cost"}.get(mode, "Acquire new customers profitably"),
                            audience="Prospecting: men 22-45, India" if mode == "inc" else "Warm audiences and brand searchers",
                            owner=owners[ch]))
    for b in C.BURSTS:
        code, name, ch, s, e, spend, cpc, cvr, newsh, focus, promo, obj, aud = b
        if e < start or s > as_of:
            continue
        out.append(dict(code=code, family=code, name=name, channel=ch, start=max(s, start), end=min(e, as_of), spend=spend, cpc=cpc,
                        cvr=cvr, new=newsh, mode="inc", claim=0.0, focus=focus, growth=0.0, promo=promo, objective=obj, audience=aud,
                        owner=owners[ch] if code != "IG-INF-IKAT-JUL" else 11))
    out.sort(key=lambda c: (c["start"], c["code"]))
    for i, c in enumerate(out, 1):
        c["id"] = i
    return out
