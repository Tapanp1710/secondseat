"""Seed Sunday demo data (SYNTHETIC): businesses Kirana and WovenWhale, three demo users, catalogues, opening stock and a
week of demo sales. Idempotent: existing rows are left alone.

Usage: SEED_DATABASE_URL=postgresql://ss_seeder:...@host:port/db DEMO_USER_PASSWORD=... python scripts/seed_sunday.py
The password is read from the environment and only its bcrypt hash is stored.
Safety: refuses a non-local database host unless --allow-remote-host names that exact host, so synthetic demo data and
demo logins reach a hosted (production) database only by an explicit, deliberate choice.
"""
import argparse
import os
import random
import sys
from datetime import datetime, timedelta, timezone

import bcrypt
import psycopg
from urllib.parse import urlsplit

BUSINESSES = [
    ("kirana", "Sharma Kirana Store", "kirana", "Neighbourhood grocery, Indiranagar (demo)"),
    ("wovenwhale", "WovenWhale", "fashion", "Contemporary Indian fashion retail (demo)"),
]
# Round 6: the product formerly called Sunday is named Kaira. The demo login e-mails (@demo.sunday.app) stay as they are
# (stored accounts, docs and tests use them); only the names people see change. The seeder role cannot update stored rows,
# so a database seeded before the rename keeps the old demo founder name and supplier note until it is re-created.
SUPPLIER_NOTE = "Synthetic demo supplier. Kaira never contacts suppliers."
USERS = [  # email, display name, memberships
    ("ravi.kirana@demo.sunday.app", "Ravi Sharma (Kirana owner)", [("kirana", "owner")]),
    ("ananya.wovenwhale@demo.sunday.app", "Ananya Iyer (WovenWhale)", [("wovenwhale", "owner")]),
    ("founder@demo.sunday.app", "Kaira Demo Founder", [("kirana", "owner"), ("wovenwhale", "owner")]),
]
# sku, name, category, unit, price ₹/unit, stock (units), low stock (units), aliases
KIRANA = [
    ("VEG-POT", "Potatoes", "Vegetables", "kg", 40, 60, 10, ["potato", "potatoes", "aloo", "alu", "aaloo"]),
    ("VEG-ONI", "Onions", "Vegetables", "kg", 45, 50, 10, ["onion", "onions", "pyaaz", "pyaz", "kanda"]),
    ("VEG-TOM", "Tomatoes", "Vegetables", "kg", 35, 30, 8, ["tomato", "tomatoes", "tamatar"]),
    ("VEG-GIN", "Ginger", "Vegetables", "kg", 160, 4, 1, ["ginger", "adrak"]),
    ("VEG-GAR", "Garlic", "Vegetables", "kg", 220, 3, 1, ["garlic", "lahsun", "lehsun"]),
    ("VEG-CHI", "Green chillies", "Vegetables", "kg", 80, 3, 1, ["chilli", "chillies", "green chilli", "mirchi", "hari mirch"]),
    ("VEG-COR", "Coriander", "Vegetables", "pack", 10, 25, 5, ["coriander", "dhaniya", "dhania"]),
    ("FRU-BAN", "Bananas", "Fruits", "kg", 60, 20, 5, ["banana", "bananas", "kela", "kele"]),
    ("FRU-APP", "Apples", "Fruits", "kg", 180, 15, 4, ["apple", "apples", "seb"]),
    ("GRN-RIC", "Rice (Sona Masoori)", "Grains", "kg", 55, 120, 20, ["rice", "chawal", "sona masoori"]),
    ("GRN-BAS", "Basmati rice", "Grains", "kg", 120, 40, 10, ["basmati"]),
    ("GRN-ATT", "Wheat flour (atta)", "Grains", "kg", 45, 80, 15, ["atta", "wheat flour", "flour", "aata"]),
    ("PUL-TOO", "Toor dal", "Pulses", "kg", 150, 40, 8, ["toor dal", "arhar dal", "tur dal", "dal", "daal"]),
    ("PUL-MOO", "Moong dal", "Pulses", "kg", 130, 25, 5, ["moong dal", "moong"]),
    ("PUL-CHA", "Chana dal", "Pulses", "kg", 95, 25, 5, ["chana dal", "chana"]),
    ("OIL-SUN", "Sunflower oil", "Oil & Ghee", "l", 140, 30, 6, ["sunflower oil", "oil", "tel", "refined"]),
    ("OIL-MUS", "Mustard oil", "Oil & Ghee", "l", 170, 15, 4, ["mustard oil", "sarson ka tel", "sarson"]),
    ("OIL-GHE", "Ghee", "Oil & Ghee", "l", 620, 8, 2, ["ghee", "desi ghee"]),
    ("SPC-SUG", "Sugar", "Staples", "kg", 44, 60, 10, ["sugar", "cheeni", "chini", "shakkar"]),
    ("SPC-SAL", "Salt", "Staples", "kg", 25, 40, 8, ["salt", "namak"]),
    ("SPC-TUR", "Turmeric powder", "Spices", "pack", 35, 30, 6, ["turmeric", "haldi"]),
    ("SPC-CHL", "Red chilli powder", "Spices", "pack", 45, 25, 5, ["red chilli powder", "lal mirch"]),
    ("DAI-MLK", "Milk (500 ml)", "Dairy", "pack", 28, 60, 15, ["milk", "doodh", "dudh"]),
    ("DAI-CUR", "Curd (400 g)", "Dairy", "pack", 40, 20, 5, ["curd", "dahi", "yogurt"]),
    ("DAI-PAN", "Paneer", "Dairy", "kg", 380, 5, 1, ["paneer"]),
    ("BAK-BRD", "Bread", "Bakery", "pack", 45, 18, 5, ["bread", "double roti", "pav"]),
    ("BAK-EGG", "Eggs (tray of 6)", "Bakery", "pack", 48, 25, 6, ["eggs", "egg", "anda", "ande"]),
    ("BEV-TEA", "Tea powder", "Beverages", "pack", 120, 20, 4, ["tea", "chai", "chai patti", "tea powder"]),
    ("HOU-SOP", "Soap", "Household", "piece", 35, 50, 10, ["soap", "sabun"]),
    ("HOU-DET", "Detergent", "Household", "kg", 110, 20, 5, ["detergent", "surf", "washing powder"]),
]
# Devanagari and Telugu (romanised + script) names, so spoken Hindi/Telugu transcripts resolve products
# (docs/sunday/VOICE_PIPELINE.md). Added to new catalogues and merged into existing ones (idempotent).
LOCAL_ALIASES = {
    "VEG-POT": ["आलू", "bangaladumpa", "alugadda", "బంగాళాదుంప"], "VEG-ONI": ["प्याज", "ullipaya", "ఉల్లిపాయ"],
    "VEG-TOM": ["टमाटर", "tamata", "టమాటా"], "VEG-GIN": ["अदरक", "allam"], "VEG-GAR": ["लहसुन", "vellulli"],
    "VEG-CHI": ["हरी मिर्च", "pachimirchi"], "VEG-COR": ["धनिया", "kothimeera"], "FRU-BAN": ["केला", "केले", "aratipandu"],
    "FRU-APP": ["सेब"], "GRN-RIC": ["चावल", "biyyam", "బియ్యం"], "GRN-ATT": ["आटा", "godhuma pindi"],
    "PUL-TOO": ["अरहर दाल", "दाल", "kandi pappu", "pappu"], "PUL-MOO": ["मूंग दाल", "pesara pappu"],
    "PUL-CHA": ["चना दाल", "senaga pappu"], "OIL-SUN": ["तेल", "nune"], "OIL-MUS": ["सरसों का तेल", "ava nune"],
    "OIL-GHE": ["घी", "neyyi"], "SPC-SUG": ["चीनी", "शक्कर", "panchadara", "chakkera"], "SPC-SAL": ["नमक", "uppu"],
    "SPC-TUR": ["हल्दी", "pasupu"], "SPC-CHL": ["लाल मिर्च", "karam"], "DAI-MLK": ["दूध", "paalu"], "DAI-CUR": ["दही", "perugu"],
    "DAI-PAN": ["पनीर"], "BAK-EGG": ["अंडे", "अंडा", "gudlu"], "BEV-TEA": ["चाय", "tea podi"], "HOU-SOP": ["साबुन", "sabbu"],
}
# Round 3c: Devanagari and Telugu-script names for every product (and common romanised spellings) that lacked them.
# Data only: no price, stock or unit changes.
_MORE_ALIASES = {
    "VEG-POT": ["ఆలుగడ్డ"], "VEG-ONI": ["ఉల్లిగడ్డ", "प्याज़"], "VEG-TOM": ["టమాట", "टमाटा"],
    "VEG-GIN": ["అల్లం"], "VEG-GAR": ["వెల్లుల్లి", "लहसन", "lahsan"],
    "VEG-CHI": ["పచ్చిమిర్చి", "మిర్చి", "मिर्ची", "हरी मिर्ची", "pachi mirchi"], "VEG-COR": ["కొత్తిమీర", "धनिया पत्ती"],
    "FRU-BAN": ["అరటిపండు", "అరటిపండ్లు", "అరటి పండ్లు"], "FRU-APP": ["ఆపిల్", "एप्पल", "aapil"],
    "GRN-RIC": ["బియ్యము"], "GRN-BAS": ["बासमती", "బాస్మతి", "basmathi"], "GRN-ATT": ["గోధుమ పిండి", "गेहूं का आटा"],
    "PUL-TOO": ["కందిపప్పు", "तूर दाल", "toor"], "PUL-MOO": ["పెసరపప్పు", "मूंग", "mung", "moong daal"],
    "PUL-CHA": ["శనగపప్పు", "चना", "chana daal"], "OIL-SUN": ["రిఫైండ్ ఆయిల్", "రిఫైండ్", "रिफाइंड", "सूरजमुखी तेल", "నూనె"],
    "OIL-MUS": ["ఆవ నూనె", "सरसों तेल", "sarson tel"], "OIL-GHE": ["నెయ్యి", "देसी घी"],
    "SPC-SUG": ["పంచదార", "చక్కెర", "cheeni"], "SPC-SAL": ["ఉప్పు"], "SPC-TUR": ["పసుపు"],
    "SPC-CHL": ["కారం", "लाल मिर्च पाउडर", "mirchi powder"], "DAI-MLK": ["పాలు"], "DAI-CUR": ["పెరుగు"],
    "DAI-PAN": ["పనీర్", "paneeru"], "BAK-BRD": ["ब्रेड", "బ్రెడ్", "pav roti"], "BAK-EGG": ["గుడ్లు", "కోడిగుడ్లు", "अंडों"],
    "BEV-TEA": ["चाय पत्ती", "టీ పొడి", "చాయ్ పత్తి", "teapodi"], "HOU-SOP": ["సబ్బు"],
    "HOU-DET": ["डिटर्जेंट", "सर्फ", "వాషింగ్ పౌడర్", "డిటర్జెంట్", "సర్ఫ్", "kapde dhone ka powder"],
}
for _sku, _extra in _MORE_ALIASES.items():
    LOCAL_ALIASES[_sku] = LOCAL_ALIASES.get(_sku, []) + [x for x in _extra if x not in LOCAL_ALIASES.get(_sku, [])]
KIRANA = [(s, n, c, u, pr, st, lo, al + [x for x in LOCAL_ALIASES.get(s, []) if x not in al]) for s, n, c, u, pr, st, lo, al in KIRANA]
WOVENWHALE = [
    ("WW-KUR-LIN", "Linen kurta (autumn)", "Kurtas", "piece", 1899, 42, 10, ["linen kurta", "kurta"]),
    ("WW-KUR-COT", "Cotton block-print kurta", "Kurtas", "piece", 1299, 65, 12, ["cotton kurta", "block print kurta"]),
    ("WW-SAR-SIL", "Silk-blend saree", "Sarees", "piece", 4499, 18, 5, ["saree", "silk saree"]),
    ("WW-DUP-MUL", "Mulmul dupatta", "Dupattas", "piece", 699, 80, 15, ["dupatta"]),
    ("WW-SHI-LIN", "Linen shirt", "Shirts", "piece", 1599, 54, 10, ["linen shirt", "shirt"]),
    ("WW-PAN-PAL", "Palazzo pants", "Bottoms", "piece", 999, 70, 12, ["palazzo"]),
    ("WW-JAC-NEH", "Nehru jacket", "Jackets", "piece", 2299, 22, 6, ["nehru jacket", "jacket"]),
    ("WW-STO-WOO", "Wool-blend stole", "Accessories", "piece", 1199, 35, 8, ["stole"]),
    ("WW-TOT-CAN", "Canvas tote", "Accessories", "piece", 549, 90, 15, ["tote", "bag"]),
    ("WW-FAB-LIN", "Linen fabric (per metre)", "Fabric", "piece", 449, 300, 60, ["linen fabric", "fabric"]),
]

# Synthetic suppliers (migration 0026). (name, phone, email, product categories / sku prefixes they supply). Fictional:
# the phone numbers are not real (+91 00000 …) and the e-mail domain is the reserved .invalid TLD; nothing is ever sent.
SUPPLIERS = {
    "kirana": [
        ("Fresh Farm Vegetables (synthetic)", "+91 00000 00101", "orders@freshfarm.example.invalid", ["Vegetables", "Fruits"]),
        ("Annapurna Grains & Pulses (synthetic)", "+91 00000 00102", "sales@annapurna.example.invalid", ["Grains", "Pulses", "Staples", "Spices"]),
        ("Daily Dairy Co. (synthetic)", "+91 00000 00103", None, ["Dairy", "Bakery"]),
        ("City Wholesale FMCG (synthetic)", "+91 00000 00104", "desk@citywholesale.example.invalid", ["Oil & Ghee", "Beverages", "Household"]),
    ],
    "wovenwhale": [
        ("Jaipur Block Print Collective (synthetic)", "+91 00000 00201", "studio@jaipurblock.example.invalid", ["Kurtas", "Dupattas", "Bottoms"]),
        ("Varanasi Silk House (synthetic)", "+91 00000 00202", None, ["Sarees", "Accessories"]),
        ("Linen Mills Co. (synthetic)", "+91 00000 00203", "trade@linenmills.example.invalid", ["Shirts", "Jackets", "Fabric"]),
    ],
}


def seed_suppliers(conn) -> None:
    """Idempotent: adds missing suppliers and links only products that have no supplier yet. Skipped before migration 0026."""
    if not conn.execute("select to_regclass('sd.suppliers')").fetchone()[0]:
        print("sd.suppliers not present (migration 0026 not applied): suppliers skipped")
        return
    for bid, sups in SUPPLIERS.items():
        for name, phone, email, cats in sups:
            conn.execute("""insert into sd.suppliers(business_id, name, phone, email, notes, synthetic) values (%s, %s, %s, %s, %s, true)
                            on conflict (business_id, name) do nothing""",
                         (bid, name, phone, email, SUPPLIER_NOTE))
            sid = conn.execute("select id from sd.suppliers where business_id = %s and name = %s", (bid, name)).fetchone()[0]
            conn.execute("""update sd.products set supplier_id = %s where business_id = %s and supplier_id is null and category = any(%s)""",
                         (sid, bid, cats))
    print("suppliers: synthetic suppliers present and linked")


def guard(url: str, allow_host: str | None) -> None:
    host = urlsplit(url).hostname or ""
    if host not in ("localhost", "127.0.0.1", "::1") and host != allow_host:
        raise SystemExit(f"refusing to seed demo data into non-local host {host!r} "
                         f"(pass --allow-remote-host {host} only if you want demo businesses there)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Seed Kaira SYNTHETIC demo data (businesses Kirana and WovenWhale)")
    ap.add_argument("--allow-remote-host", help="the exact non-local database host you deliberately want to seed")
    a = ap.parse_args(argv)
    url, pw = os.environ.get("SEED_DATABASE_URL"), os.environ.get("DEMO_USER_PASSWORD")
    if not url or not pw or len(pw) < 12:
        print("SEED_DATABASE_URL and DEMO_USER_PASSWORD (12+ chars) are required", file=sys.stderr)
        return 2
    guard(url, a.allow_remote_host)
    h = bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()
    rnd = random.Random(20261116)  # deterministic demo history
    with psycopg.connect(url) as conn:
        for bid, name, kind, tag in BUSINESSES:
            conn.execute("""insert into sd.businesses(id, name, kind, tagline) values (%s, %s, %s, %s)
                            on conflict (id) do nothing""", (bid, name, kind, tag))
        uid = {}
        for email, display, members in USERS:
            row = conn.execute("select id from ss.app_users where email = %s", (email,)).fetchone()
            if not row:
                row = conn.execute("""insert into ss.app_users(email, display_name, role, password_hash) values (%s, %s, 'viewer', %s)
                                      returning id""", (email, display, h)).fetchone()
                print(f"created user {email}")
            uid[email] = row[0]
            for bid, role in members:
                conn.execute("""insert into sd.business_members(business_id, user_id, role) values (%s, %s, %s)
                                on conflict (business_id, user_id) do nothing""", (bid, row[0], role))
        for bid, items in (("kirana", KIRANA), ("wovenwhale", WOVENWHALE)):
            if conn.execute("select count(*) from sd.products where business_id = %s", (bid,)).fetchone()[0]:
                merged = 0
                for sku, *_rest, aliases in items:  # add missing local-language aliases only; nothing else changes
                    merged += conn.execute("""update sd.products set aliases = aliases || array(select a from unnest(%s::text[]) a
                                              where a <> all(aliases)) where business_id = %s and sku = %s
                                              and not (%s::text[] <@ aliases)""", (aliases, bid, sku, aliases)).rowcount
                print(f"{bid}: products exist, catalogue left unchanged" + (f" (local-language aliases added to {merged})" if merged else ""))
                continue
            ids = []
            for sku, name, cat, unit, price, stock, low, aliases in items:
                pid = conn.execute("""insert into sd.products(business_id, sku, name, category, unit, price_paise, stock_milli, low_stock_milli,
                                      aliases, description) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
                                   (bid, sku, name, cat, unit, price * 100, stock * 1000, low * 1000, aliases,
                                    f"{name} (demo catalogue)")).fetchone()[0]
                conn.execute("""insert into sd.inventory_movements(business_id, product_id, delta_milli, reason, ref)
                                values (%s, %s, %s, 'seed', 'opening stock (demo)')""", (bid, pid, stock * 1000))
                ids.append((pid, unit, price * 100, stock * 1000))
            # a week of demo storefront sales so the dashboard has history (clearly demo data)
            owner = uid["founder@demo.sunday.app"]
            now = datetime.now(timezone.utc)
            n = 0
            for day in range(7, 0, -1):
                for _ in range(rnd.randint(4, 9)):
                    lines = rnd.sample(ids, rnd.randint(1, 3))
                    at = now - timedelta(days=day, hours=rnd.randint(0, 10), minutes=rnd.randint(0, 59))
                    items_ = []
                    for pid, unit, price, stock in lines:
                        q = rnd.choice([500, 1000, 2000]) if unit in ("kg", "l") else rnd.choice([1000, 2000])
                        items_.append((pid, q, price, price * q // 1000))
                    total = sum(x[3] for x in items_)
                    n += 1
                    oid = conn.execute("""insert into sd.orders(business_id, channel, status, customer_name, total_paise, idempotency_key,
                                          created_by, created_at) values (%s, 'storefront', 'completed', 'Demo customer', %s, %s, %s, %s)
                                          returning id""", (bid, total, f"seed-{bid}-{n}", owner, at)).fetchone()[0]
                    for pid, q, price, line in items_:
                        conn.execute("""insert into sd.order_items(order_id, business_id, product_id, qty_milli, unit_price_paise, line_paise)
                                        values (%s,%s,%s,%s,%s,%s)""", (oid, bid, pid, q, price, line))
                        conn.execute("update sd.products set stock_milli = stock_milli - %s where id = %s", (q, pid))
                        conn.execute("""insert into sd.inventory_movements(business_id, product_id, delta_milli, reason, ref, at)
                                        values (%s, %s, %s, 'storefront_order', %s, %s)""", (bid, pid, -q, f"order:{oid}", at))
            print(f"{bid}: {len(ids)} products, {n} demo orders")
        seed_suppliers(conn)
        conn.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
