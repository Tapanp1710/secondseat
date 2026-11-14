"""Static reference data for the fictional WovenWhale (Simulated) organisation.

All names (people, suppliers, products, campaigns, coupon codes) are invented for this
simulation. Calendar anchors (Raksha Bandhan, Navratri, Diwali 2026 ...) are public dates.
"""
from __future__ import annotations

import datetime as dt

GENERATOR_VERSION = "ww-1.0.0"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
D = dt.date

ORG_NAME = "WovenWhale (Simulated)"
ORG_TAGLINE = "Handwoven menswear, made slowly by people who know their looms."
BANNER = "SIMULATED DEMO ORGANISATION — ALL BUSINESS DATA IS SYNTHETIC."
SAANJH_NAME = "Saanjh Threads Pvt. Ltd. (Simulated)"
STAFF_DOMAIN = "wovenwhale.example"
CUSTOMER_DOMAIN = "customers.example"

DEFAULT_SEED = 20261110
DEFAULT_START = D(2026, 5, 13)
DEFAULT_AS_OF = D(2026, 11, 10)

# ───────────────────────── people ─────────────────────────
DEPARTMENTS = ["Management", "Finance", "Marketing", "Sales", "Customer Support", "Inventory",
               "Procurement", "Warehouse", "Delivery", "Website Operations"]
# id, name, title, department, monthly gross salary (INR), joined (None = before the window)
EMPLOYEES = [
    (1, "Ritika Banerjee", "Chief Executive Officer & Co-founder", "Management", 135000, None),
    (2, "Aravind Krishnamurthy", "Chief Operating Officer & Co-founder", "Management", 126000, None),
    (3, "Sameer Joshi", "Head of Strategy & Planning", "Management", 78000, None),
    (4, "Lavanya Reddy", "Business Analyst", "Management", 33000, None),
    (5, "Deepak Agarwal", "Head of Finance", "Finance", 84000, None),
    (6, "Shalini Menon", "Finance Manager", "Finance", 48000, None),
    (7, "Karthik Iyer", "FP&A Analyst", "Finance", 28500, None),
    (8, "Pooja Jain", "Accounts Executive", "Finance", 16500, None),
    (9, "Nikita Sharma", "Head of Marketing", "Marketing", 81000, None),
    (10, "Rahul Bose", "Marketing Manager (Performance)", "Marketing", 45000, None),
    (11, "Tara D'Souza", "Social & Influencer Lead", "Marketing", 33000, None),
    (12, "Vivek Nair", "CRM & Retention Manager", "Marketing", 36000, None),
    (13, "Ayesha Khan", "Content & Brand Lead", "Marketing", 30000, None),
    (14, "Harish Pillai", "Marketplace Marketing Executive", "Marketing", 18000, None),
    (15, "Manoj Kulkarni", "Head of Sales (Wholesale & Marketplaces)", "Sales", 66000, None),
    (16, "Sneha Patil", "Marketplace Account Manager", "Sales", 28500, None),
    (17, "Imran Sheikh", "Wholesale Account Manager", "Sales", 27000, None),
    (18, "Divya Rao", "Sales Executive", "Sales", 15000, None),
    (19, "Anjali Verma", "Customer Support Manager", "Customer Support", 39000, None),
    (20, "Rohit Das", "Support Team Lead", "Customer Support", 21000, None),
    (21, "Kavya Hegde", "Support Agent", "Customer Support", 15000, None),
    (22, "Farhan Ali", "Support Agent", "Customer Support", 15000, None),
    (23, "Meghna Sen", "Support Agent", "Customer Support", 15000, None),
    (24, "Sanjay Yadav", "Support Agent", "Customer Support", 15000, None),
    (25, "Priyanka Ghosh", "Support Agent", "Customer Support", 15000, None),
    (26, "Nisha Fernandes", "Support Agent (Festive Contract)", "Customer Support", 15000, D(2026, 9, 28)),
    (27, "Yusuf Pathan", "Support Agent (Festive Contract)", "Customer Support", 15000, D(2026, 10, 5)),
    (28, "Suresh Raman", "Inventory Manager", "Inventory", 45000, None),
    (29, "Neha Gupta", "Inventory Planner", "Inventory", 25500, None),
    (30, "Ajay Thakur", "Stock Controller", "Inventory", 18000, None),
    (31, "Ritu Malhotra", "Demand Planner", "Inventory", 27000, None),
    (32, "Venkatesh Rao", "Head of Procurement", "Procurement", 63000, None),
    (33, "Lakshmi Subramanian", "Sourcing Manager (Handloom)", "Procurement", 36000, None),
    (34, "Gaurav Mehta", "Supplier Quality Lead", "Procurement", 30000, None),
    (35, "Fatima Qureshi", "Procurement Executive", "Procurement", 16500, None),
    (36, "Ramesh Gowda", "Warehouse Manager", "Warehouse", 33000, None),
    (37, "Prakash Naik", "Shift Supervisor", "Warehouse", 16500, None),
    (38, "Sunil Kumar", "Packing Associate", "Warehouse", 15000, None),
    (39, "Mohan Shetty", "Packing Associate", "Warehouse", 15000, None),
    (40, "Asha Bhat", "QC Inspector", "Warehouse", 15000, None),
    (41, "Kiran Poojary", "Returns Processing Associate", "Warehouse", 15000, None),
    (42, "Nitin Chauhan", "Logistics Manager", "Delivery", 42000, None),
    (43, "Swati Kulkarni", "Courier Partner Coordinator", "Delivery", 19500, None),
    (44, "Abdul Rehman", "RTO & NDR Executive", "Delivery", 15000, None),
    (45, "Pradeep Singh", "Last-mile Coordinator", "Delivery", 15000, None),
    (46, "Arjun Menon", "Head of Website & Technology", "Website Operations", 87000, None),
    (47, "Sana Mirza", "Frontend Engineer", "Website Operations", 42000, None),
    (48, "Varun Saxena", "Backend & Payments Engineer", "Website Operations", 45000, None),
    (49, "Ishita Roy", "QA Engineer", "Website Operations", 27000, None),
    (50, "Kunal Desai", "Product Designer", "Website Operations", 33000, None),
]
EMP = {e[0]: e for e in EMPLOYEES}
EMP_BY_DEPT: dict[str, list[int]] = {d: [e[0] for e in EMPLOYEES if e[3] == d] for d in DEPARTMENTS}
DEPT_HEAD = {"Management": 1, "Finance": 5, "Marketing": 9, "Sales": 15, "Customer Support": 19, "Inventory": 28,
             "Procurement": 32, "Warehouse": 36, "Delivery": 42, "Website Operations": 46}
SUPPORT_AGENTS = [20, 21, 22, 23, 24, 25, 26, 27]

# ───────────────────────── geography ─────────────────────────
# city, state, zone (relative to the Bengaluru fulfilment centre), weight
CITIES = [
    ("Bengaluru", "Karnataka", "local", 16), ("Hyderabad", "Telangana", "metro", 10), ("Chennai", "Tamil Nadu", "metro", 9),
    ("Mumbai", "Maharashtra", "metro", 11), ("Pune", "Maharashtra", "metro", 7), ("New Delhi", "Delhi", "metro", 9),
    ("Kolkata", "West Bengal", "metro", 5), ("Kochi", "Kerala", "tier2", 4), ("Ahmedabad", "Gujarat", "metro", 4),
    ("Jaipur", "Rajasthan", "tier2", 3), ("Mysuru", "Karnataka", "tier2", 2), ("Coimbatore", "Tamil Nadu", "tier2", 2.5),
    ("Visakhapatnam", "Andhra Pradesh", "tier2", 2), ("Thiruvananthapuram", "Kerala", "tier2", 2), ("Mangaluru", "Karnataka", "tier2", 1.5),
    ("Indore", "Madhya Pradesh", "tier2", 1.5), ("Lucknow", "Uttar Pradesh", "tier2", 1.5), ("Chandigarh", "Chandigarh", "tier2", 1.5),
    ("Bhubaneswar", "Odisha", "tier2", 1.2), ("Nagpur", "Maharashtra", "tier2", 1), ("Guwahati", "Assam", "remote", 0.8),
    ("Dehradun", "Uttarakhand", "remote", 0.6), ("Panaji", "Goa", "tier2", 0.8), ("Madurai", "Tamil Nadu", "tier2", 1.2),
    ("Vijayawada", "Andhra Pradesh", "tier2", 1.2), ("Shillong", "Meghalaya", "remote", 0.3), ("Jammu", "Jammu and Kashmir", "remote", 0.4),
]
SLA = {"local": 2, "metro": 3, "tier2": 5, "remote": 7}      # promised transit days after dispatch-ready
TRANSIT = {"local": 1, "metro": 2, "tier2": 3, "remote": 5}  # typical carrier transit days

FIRST = ["Aarav", "Vihaan", "Aditya", "Arjun", "Rohan", "Karan", "Siddharth", "Kabir", "Ishaan", "Rahul", "Amit", "Vikram",
         "Nikhil", "Pranav", "Manish", "Sandeep", "Harish", "Imran", "Faisal", "Gurpreet", "Abhishek", "Tejas", "Varun", "Naveen",
         "Shreyas", "Ankit", "Kunal", "Sachin", "Dinesh", "Mahesh", "Ravi", "Srinivas", "Ashwin", "Akash", "Yash", "Omkar",
         "Joseph", "Thomas", "Anand", "Hemant", "Deepak", "Gautam", "Rakesh", "Sunil", "Arvind", "Mohit", "Zubair", "Salman",
         "Ananya", "Diya", "Isha", "Kavya", "Meera", "Neha", "Priya", "Riya", "Sneha", "Shruti", "Divya", "Lakshmi"]
LAST = ["Sharma", "Verma", "Gupta", "Singh", "Patel", "Shah", "Mehta", "Iyer", "Nair", "Menon", "Reddy", "Rao", "Naidu",
        "Pillai", "Das", "Banerjee", "Chatterjee", "Ghosh", "Sen", "Bose", "Joshi", "Kulkarni", "Deshmukh", "Patil", "Pawar",
        "Khan", "Ansari", "Qureshi", "Siddiqui", "Kapoor", "Malhotra", "Chopra", "Arora", "Bhatia", "Sethi", "Gill", "Mishra",
        "Tiwari", "Yadav", "Pandey", "Agarwal", "Jain", "Bansal", "Krishnan", "Hegde", "Shetty", "Kamath", "Bhat", "D'Cruz", "Mathew"]

# ───────────────────────── suppliers ─────────────────────────
# id, code, name, city, state, speciality, kind, base_lead_days, onboarded_on,
# p_late by month (May..Nov), mean delay days when late, unit-cost factor
SUPPLIERS = [
    (1, "NGU", "Nalgonda Ikat Garment Unit", "Nalgonda", "Telangana", "Ikat shirt stitching from hand-tied ikat yardage", "garment", 14, D(2023, 8, 1),
     [.12, .16, .40, .48, .42, .38, .36], 7.5, 1.00),
    (2, "SAW", "Sutradhar Apparel Works", "Hyderabad", "Telangana", "Premium shirt stitching with fast turnaround", "garment", 9, D(2024, 11, 15),
     [.06, .06, .06, .06, .07, .08, .08], 2.0, 1.09),
    (3, "KSC", "Kalakriti Stitching Co", "Machilipatnam", "Andhra Pradesh", "Kalamkari shirts", "garment", 15, D(2023, 3, 10),
     [.14, .14, .15, .15, .14, .16, .16], 4.0, 1.00),
    (4, "DTC", "Dhakai Tailoring Collective", "Kolkata", "West Bengal", "Jamdani shirts", "garment", 18, D(2023, 1, 20),
     [.26, .23, .20, .17, .14, .12, .12], 5.0, 1.00),
    (5, "SGH", "Shantipur Garment House", "Nadia", "West Bengal", "Handloom shirts and kurtas", "garment", 16, D(2022, 11, 5),
     [.15, .15, .16, .16, .18, .20, .20], 4.0, 1.00),
    (6, "BPG", "Bagru Print Garments", "Jaipur", "Rajasthan", "Hand block-printed shirts", "garment", 12, D(2023, 6, 18),
     [.10, .10, .10, .11, .11, .12, .12], 3.0, 1.00),
    (7, "TLM", "Tiruppur Linen Makers", "Tiruppur", "Tamil Nadu", "Linen-blend shirts", "garment", 12, D(2024, 2, 1),
     [.08, .08, .08, .08, .09, .09, .09], 3.0, 1.00),
    (8, "KKW", "Kutch Kurta Works", "Bhuj", "Gujarat", "Mirror-work and kantha kurtas", "garment", 17, D(2023, 9, 25),
     [.18, .18, .20, .24, .30, .30, .28], 5.0, 1.00),
    (9, "RPT", "Raghurajpur Pattachitra Tailors", "Puri", "Odisha", "Pattachitra printed shirts", "garment", 16, D(2024, 4, 12),
     [.20, .20, .20, .21, .21, .22, .22], 4.5, 1.00),
    (10, "BSL", "Bengaluru Stitch Lab", "Bengaluru", "Karnataka", "Jacquard, stripe and motif shirts", "garment", 10, D(2022, 7, 1),
     [.09, .09, .09, .09, .10, .11, .11], 2.5, 1.00),
    (11, "CGC", "Coromandel Garment Co", "Chennai", "Tamil Nadu", "Kurtas and Kalamkari shirts (alternate unit)", "garment", 11, D(2024, 8, 20),
     [.10, .10, .10, .10, .10, .12, .12], 3.0, 1.06),
    (12, "PIW", "Pochampally Ikat Weavers Co-op", "Bhoodan Pochampally", "Telangana", "Double-ikat cotton yardage", "weaver", 30, D(2022, 5, 1), [.2] * 7, 6, 1),
    (13, "SJW", "Shantipur Jamdani Weavers Society", "Shantipur", "West Bengal", "Jamdani cotton yardage", "weaver", 35, D(2022, 9, 1), [.2] * 7, 6, 1),
    (14, "PKB", "Pedana Kalamkari Block Printers", "Pedana", "Andhra Pradesh", "Kalamkari block-printed cotton", "weaver", 25, D(2023, 1, 9), [.15] * 7, 5, 1),
    (15, "BLL", "Bhagalpur Linen Looms", "Bhagalpur", "Bihar", "Linen-blend yardage", "weaver", 28, D(2023, 11, 2), [.15] * 7, 5, 1),
    (16, "CHS", "Chendamangalam Handloom Society", "Chendamangalam", "Kerala", "Handloom cotton and kasavu", "weaver", 30, D(2023, 4, 4), [.15] * 7, 5, 1),
    (17, "KMC", "Kutch Mirror Craft Collective", "Bhuj", "Gujarat", "Mirror-work embroidery panels", "weaver", 26, D(2023, 9, 1), [.2] * 7, 6, 1),
    (18, "VCL", "Venkatagiri Cotton Looms", "Venkatagiri", "Andhra Pradesh", "Fine-count cotton yardage", "weaver", 24, D(2024, 3, 15), [.12] * 7, 4, 1),
    (19, "SIW", "Sambalpur Ikat Weavers", "Sambalpur", "Odisha", "Single-ikat cotton yardage", "weaver", 32, D(2024, 6, 1), [.2] * 7, 6, 1),
    (20, "MHC", "Maheshwar Handloom Cluster", "Maheshwar", "Madhya Pradesh", "Cotton-silk handloom yardage", "weaver", 30, D(2024, 1, 20), [.15] * 7, 5, 1),
    (21, "RPA", "Raghurajpur Patta Artisans", "Raghurajpur", "Odisha", "Hand-painted pattachitra panels", "weaver", 28, D(2024, 4, 12), [.2] * 7, 6, 1),
    (22, "IVD", "Indigo Vat Dyehouse", "Bagru", "Rajasthan", "Natural indigo vat dyeing", "dyer", 12, D(2023, 6, 1), [.12] * 7, 3, 1),
    (23, "END", "Erode Natural Dyes", "Erode", "Tamil Nadu", "Natural and azo-free yarn dyeing", "dyer", 10, D(2022, 10, 10), [.1] * 7, 3, 1),
    (24, "TPH", "Tiruppur Process House", "Tiruppur", "Tamil Nadu", "Garment washing and pre-shrinking", "dyer", 7, D(2024, 2, 1), [.1] * 7, 2, 1),
    (25, "SDW", "Sanganer Dye Works", "Sanganer", "Rajasthan", "Block-print fabric dyeing", "dyer", 10, D(2023, 6, 18), [.12] * 7, 3, 1),
    (26, "EKP", "EcoKraft Packaging", "Pune", "Maharashtra", "Recycled kraft mailers and boxes", "packaging", 7, D(2022, 6, 1), [.08] * 7, 2, 1),
    (27, "BCB", "Bharat Corrugated Boxes", "Bengaluru", "Karnataka", "Corrugated shipper cartons", "packaging", 4, D(2022, 6, 1), [.08] * 7, 2, 1),
    (28, "TLC", "Tag & Label Co", "Mumbai", "Maharashtra", "Swing tags and care labels", "packaging", 10, D(2023, 2, 1), [.1] * 7, 3, 1),
    (29, "GPS", "GreenPack Solutions", "Bengaluru", "Karnataka", "Compostable garment bags and mailers", "packaging", 5, D(2026, 6, 20), [.08] * 7, 2, 1),
    (30, "CSB", "Coconut Shell Buttons Co", "Alappuzha", "Kerala", "Coconut-shell and horn buttons", "trims", 14, D(2023, 3, 1), [.1] * 7, 3, 1),
    (31, "STT", "Sutra Threads & Trims", "Surat", "Gujarat", "Threads, interlinings and trims", "trims", 8, D(2022, 8, 1), [.1] * 7, 2, 1),
    (32, "LLM", "Label Loom Mumbai", "Mumbai", "Maharashtra", "Woven brand labels", "trims", 12, D(2023, 5, 1), [.1] * 7, 3, 1),
]
SUP = {s[0]: s for s in SUPPLIERS}
SUP_BY_CODE = {s[1]: s[0] for s in SUPPLIERS}
GARMENT_SUPPLIERS = [s[0] for s in SUPPLIERS if s[6] == "garment"]
# capability-compatible alternate units for supplier moves
ALTERNATES = {1: [2, 10], 3: [11], 4: [5], 5: [11, 10], 6: [10], 7: [10], 8: [11, 5], 9: [6], 10: [2], 11: [5], 2: [10]}

# ───────────────────────── catalogue ─────────────────────────
SIZES = ["S", "M", "L", "XL", "XXL"]
SIZE_CURVE = {"S": 0.11, "M": 0.27, "L": 0.31, "XL": 0.20, "XXL": 0.11}
SIZE_PROFILES = {5: SIZES, 4: ["M", "L", "XL", "XXL"], 3: ["M", "L", "XL"], 41: ["S", "M", "L", "XL"]}
# category, subcategory pool, style pool, fabric, count, [(supplier code, n)], price lo, hi, season, sku prefix, pattern code
CATALOG = [
    ("Ikat Shirts", ["Ikat"], ["Band-Collar", "Camp-Collar", "Full-Sleeve", "Relaxed Half-Sleeve", "Spread-Collar"], "cotton", 10,
     [("NGU", 7), ("BSL", 3)], 1099, 1399, "all-season", "SH", "IKT"),
    ("Jamdani Shirts", ["Jamdani"], ["Band-Collar", "Full-Sleeve", "Kurta-Collar", "Spread-Collar"], "handloom cotton", 8,
     [("DTC", 8)], 1199, 1699, "all-season", "SH", "JMD"),
    ("Kalamkari Shirts", ["Kalamkari"], ["Camp-Collar", "Band-Collar", "Half-Sleeve", "Full-Sleeve"], "cotton", 8,
     [("KSC", 8)], 899, 1299, "all-season", "SH", "KLM"),
    ("Linen Shirts", ["Linen Blend"], ["Band-Collar", "Camp-Collar", "Full-Sleeve", "Relaxed Half-Sleeve"], "linen blend", 9,
     [("TLM", 9)], 1099, 1499, "summer", "SH", "LIN"),
    ("Printed Shirts", ["Block Print", "Pattachitra", "Paisley"], ["Camp-Collar", "Half-Sleeve", "Full-Sleeve"], "cotton", 9,
     [("BPG", 5), ("RPT", 4)], 599, 999, "all-season", "SH", "PRT"),
    ("Handloom Shirts", ["Jacquard", "Stripes", "Butta", "Motif"], ["Band-Collar", "Full-Sleeve", "Half-Sleeve", "Spread-Collar"], "handloom cotton", 8,
     [("BSL", 5), ("SGH", 3)], 799, 1199, "all-season", "SH", "HDL"),
    ("Kurtas", ["Kantha", "Mirror Work", "Handwoven", "Block Print"], ["Short Kurta", "Long Kurta", "Straight Kurta"], "cotton", 12,
     [("KKW", 6), ("SGH", 3), ("CGC", 3)], 999, 1799, "festive", "KU", "KRT"),
]
COLOURS = ["Indigo", "Ivory", "Charcoal", "Navy", "Maroon", "Olive", "Rust", "Ochre", "Sage", "Teal", "Ecru", "Sand",
           "Slate", "Mulberry", "Saffron", "Forest", "Clay", "Kohl", "Moss", "Turmeric", "Peacock", "Brick", "Lotus", "Smoke"]
CAT_RETURN = {"Ikat Shirts": 1.0, "Jamdani Shirts": 0.8, "Kalamkari Shirts": 1.0, "Linen Shirts": 1.1, "Printed Shirts": 1.05,
              "Handloom Shirts": 0.95, "Kurtas": 0.9}
HERO_SKU = "SH-IKT-001"          # campaign bestseller of causal chain (a)
HERO2_SKU = "SH-IKT-002"
QUALITY_SKU = "SH-KLM-004"       # size-specific (XL) batch fit defect, chain (e)
LAUNCHES = {"SH-JMD-007": D(2026, 7, 15), "SH-JMD-008": D(2026, 7, 15), "KU-KRT-009": D(2026, 9, 22), "KU-KRT-010": D(2026, 9, 22),
            "KU-KRT-011": D(2026, 9, 22), "KU-KRT-012": D(2026, 9, 22)}
PREMIUM_SKUS = {"SH-JMD-007": 2299.0, "SH-JMD-008": 2499.0}

# ───────────────────────── calendar anchors (2026) ─────────────────────────
INFLUENCER_START, INFLUENCER_END = D(2026, 7, 6), D(2026, 7, 26)
HERO_PLANNER_GAP = (D(2026, 7, 1), D(2026, 7, 12))   # reorder run for the hero missed (planner on leave)
HERO_LATE_WINDOW = (D(2026, 7, 1), D(2026, 8, 10))   # NGU hero POs in this window slip 10-14 days
HERO_SWITCH = D(2026, 8, 12)
COURIER_DEGRADE = D(2026, 8, 15)
COURIER_PARTIAL_RECOVERY = D(2026, 10, 15)
COURIER_SHIFT = D(2026, 9, 24)
BAD_RELEASE_START = dt.datetime(2026, 9, 8, 14, 0, tzinfo=IST)
BAD_RELEASE_END = dt.datetime(2026, 9, 17, 19, 0, tzinfo=IST)
QUALITY_BATCH = (D(2026, 8, 3), D(2026, 9, 3))       # defective XL batch on sale between these dates
LINEN_DISCOUNT = (D(2026, 9, 1), D(2026, 9, 14))
WHOLESALE_SPIKE = D(2026, 8, 18)
HV_CHURN = (D(2026, 9, 10), D(2026, 9, 24))
NAVRATRI = (D(2026, 10, 11), D(2026, 10, 19))
DIWALI = D(2026, 11, 8)
RELEASES = [  # tag, go-live (IST), conversion multiplier on web/app checkout (true effect), payment failure add-on
    ("r2026.05.04", dt.datetime(2026, 5, 4, 11, 0, tzinfo=IST), 1.00, 0.00),
    ("r2026.06.15", dt.datetime(2026, 6, 15, 11, 0, tzinfo=IST), 1.03, 0.00),
    ("r2026.07.20", dt.datetime(2026, 7, 20, 11, 0, tzinfo=IST), 1.00, 0.00),
    ("r2026.08.10", dt.datetime(2026, 8, 10, 11, 0, tzinfo=IST), 1.02, 0.00),
    ("r2026.09.08", BAD_RELEASE_START, 0.70, 0.26),
    ("r2026.09.17-rollback", BAD_RELEASE_END, 1.02, 0.00),
    ("r2026.10.05", dt.datetime(2026, 10, 5, 11, 0, tzinfo=IST), 1.04, 0.00),
    ("r2026.10.26", dt.datetime(2026, 10, 26, 11, 0, tzinfo=IST), 0.98, 0.01),
]

# ───────────────────────── promotions ─────────────────────────
# code, name, start, end, pct, scope category (None = sitewide), true demand uplift, owner, rationale, kind
PROMOS = [
    ("FIRSTWEAVE10", "First-order welcome 10% (max INR 300, min INR 999)", D(2026, 5, 13), D(2026, 11, 10), 10, None, 1.0, 12,
     "Standing first-order coupon for new customers; capped at INR 300 on orders of INR 999 or more.", "coupon"),
    ("TRADE35", "Wholesale trade discount", D(2026, 5, 13), D(2026, 11, 10), 35, None, 1.0, 15,
     "Standard trade terms for boutique and multi-brand wholesale accounts.", "trade"),
    ("SUMMERLINEN10", "Summer Linen Week", D(2026, 5, 18), D(2026, 5, 31), 10, "Linen Shirts", 1.30, 10,
     "Push the summer linen range while temperatures peak.", "promo"),
    ("PAYDAY12", "Payday Weekend", D(2026, 6, 1), D(2026, 6, 3), 12, None, 1.12, 10, "Month-start payday traffic.", "promo"),
    ("KALAMKARI15", "Kalamkari Fortnight", D(2026, 6, 12), D(2026, 6, 21), 15, "Kalamkari Shirts", 1.45, 9,
     "Lift Kalamkari sell-through ahead of the new block-print drop.", "promo"),
    ("INFLUENCE10", "Creator code: Ikat edit", D(2026, 7, 6), D(2026, 7, 26), 10, "Ikat Shirts", 1.10, 11,
     "Creator discount code for the July Ikat influencer collaboration.", "promo"),
    ("HANDLOOMDAY20", "National Handloom Day", D(2026, 8, 6), D(2026, 8, 9), 20, "Handloom Shirts", 1.6, 9,
     "Handloom Day storytelling with a time-boxed offer.", "promo"),
    ("RAINY30", "Monsoon Mega Sale", D(2026, 8, 13), D(2026, 8, 17), 30, None, 1.55, 10,
     "Long-weekend sitewide sale to lift a soft monsoon month.", "promo"),
    ("RAKHI15", "Rakhi Gifting Kurtas", D(2026, 8, 24), D(2026, 8, 28), 15, "Kurtas", 1.5, 11, "Raksha Bandhan gifting.", "promo"),
    ("LINEN15", "Linen Clearance (15%, two weeks)", LINEN_DISCOUNT[0], LINEN_DISCOUNT[1], 15, "Linen Shirts", 1.38, 10,
     "Release working capital tied up in overstocked summer linen (see decision record).", "promo"),
    ("NAVRATRI15", "Navratri Kurta Edit", D(2026, 10, 8), D(2026, 10, 20), 15, "Kurtas", 1.55, 9, "Navratri festive demand.", "promo"),
    ("FESTIVE20", "Diwali Festive Sale", D(2026, 10, 24), D(2026, 11, 7), 20, None, 1.35, 9,
     "Sitewide Diwali sale; matches competitor festive discounting.", "promo"),
]

# ───────────────────────── carriers ─────────────────────────
# name, base share, late prob, first-attempt fail prob, cost per parcel (INR), AWB prefix
CARRIERS = [
    ("Delhivery", 0.32, 0.08, 0.035, 62, "DL"),
    ("Blue Dart", 0.14, 0.05, 0.020, 92, "BD"),
    ("Ekart", 0.30, 0.10, 0.040, 54, "EK"),
    ("DTDC", 0.16, 0.13, 0.045, 58, "DT"),
    ("Shadowfax", 0.08, 0.11, 0.040, 48, "SF"),
]
DEGRADED_CARRIER = "Ekart"

# ───────────────────────── marketing ─────────────────────────
# always-on families: code, name, channel, daily spend, cpc, cvr, new-customer share, mode, claim prob, focus categories,
#                     cpc growth per 30 days, start date (None = window start)
FAMILIES = [
    ("PS-BRAND", "Search: brand terms", "paid_search", 900, 4.5, 0.0, 0.10, "claim", 0.065, None, 0.0, None),
    ("PS-SHIRTS", "Search: handloom shirts (generic)", "paid_search", 2600, 9.0, 0.020, 0.78, "inc", 0.0, None, 0.16, None),
    ("PS-KURTAS", "Search: men's kurtas (generic)", "paid_search", 1300, 10.0, 0.019, 0.75, "inc", 0.0, ("Kurtas",), 0.15, None),
    ("PS-PMAX", "Search: shopping feed", "paid_search", 1500, 7.0, 0.022, 0.65, "inc", 0.0, None, 0.08, None),
    ("IG-PROSP", "Instagram prospecting", "instagram", 2800, 6.5, 0.0115, 0.82, "inc", 0.0, None, 0.0, None),
    ("IG-DPA", "Instagram catalogue ads", "instagram", 1800, 5.5, 0.016, 0.50, "inc", 0.0, None, 0.0, None),
    ("RT-WEB", "Retargeting: web visitors", "retargeting", 900, 7.0, 0.0, 0.25, "claim", 0.05, None, 0.0, None),
    ("RT-APP", "Retargeting: app users", "retargeting", 500, 6.0, 0.0, 0.10, "claim", 0.045, None, 0.0, None),
    ("MP-ADS-A", "Marketplace A sponsored listings", "marketplace", 1200, 4.5, 0.028, 0.60, "inc", 0.0, None, 0.02, None),
    ("MP-ADS-B", "Marketplace B sponsored listings", "marketplace", 700, 4.0, 0.022, 0.70, "inc", 0.0, None, 0.0, D(2026, 8, 1)),
    ("SEO", "Organic search content programme", "organic_search", 600, 1.3, 0.010, 0.70, "inc", 0.0, None, 0.0, None),
]
# bursts: code, name, channel, start, end, daily spend, cpc, cvr, new share, focus (categories or SKUs), promo code, objective, audience
BURSTS = [
    ("IG-INF-LINEN-MAY", "Creator collab: summer linen", "influencer", D(2026, 5, 16), D(2026, 6, 5), 3500, 5.5, 0.013, 0.8, ("Linen Shirts",), "SUMMERLINEN10", "Launch summer linen with creators", "Men 22-40, metro, interested in sustainable fashion"),
    ("IG-INF-IKAT-JUL", "Creator collab: the Indigo Ikat shirt", "influencer", INFLUENCER_START, INFLUENCER_END, 6500, 4.2, 0.026, 0.85, (HERO_SKU,), "INFLUENCE10", "Drive demand for the Indigo Ikat bestseller", "Men 22-35, metro, menswear creators' followers"),
    ("IG-INF-JAMDANI-AUG", "Creator collab: Jamdani heritage", "influencer", D(2026, 8, 3), D(2026, 8, 23), 3000, 6.0, 0.011, 0.75, ("Jamdani Shirts",), None, "Build Jamdani awareness", "Men 28-45, heritage textiles interest"),
    ("IG-INF-KURTA-SEP", "Creator collab: festive kurtas", "influencer", D(2026, 9, 15), D(2026, 10, 5), 4000, 5.0, 0.014, 0.8, ("Kurtas",), None, "Pre-festive kurta consideration", "Men 25-45, festive shoppers"),
    ("IG-INF-FESTIVE-OCT", "Creator collab: Diwali edit", "influencer", D(2026, 10, 12), D(2026, 11, 1), 5000, 5.0, 0.016, 0.75, ("Kurtas", "Jamdani Shirts"), None, "Festive gifting", "Men and gift buyers 25-50"),
    ("IG-REELS-MONSOON", "Reels: monsoon layers", "instagram", D(2026, 7, 20), D(2026, 8, 2), 2200, 4.5, 0.008, 0.8, None, None, "Engagement during the monsoon slowdown", "Men 22-40"),
    ("IG-REELS-HANDLOOM", "Reels: Handloom Day stories", "instagram", D(2026, 8, 1), D(2026, 8, 14), 2000, 4.0, 0.010, 0.8, ("Handloom Shirts",), "HANDLOOMDAY20", "Handloom Day storytelling", "Men 22-45"),
    ("IG-REELS-FESTIVE-TEASER", "Reels: festive teaser (broad reach)", "instagram", D(2026, 9, 28), D(2026, 10, 11), 5200, 2.1, 0.0016, 0.9, None, None, "Maximise reach ahead of festive season", "Broad: men and women 18-55, all India"),
    ("IG-REELS-DIWALI", "Reels: Diwali looks", "instagram", D(2026, 10, 26), D(2026, 11, 8), 3000, 4.8, 0.011, 0.75, ("Kurtas",), "FESTIVE20", "Diwali conversion", "Men 25-45"),
    ("EM-RAINY30", "Email: Monsoon Mega Sale", "email", D(2026, 8, 13), D(2026, 8, 16), 450, 0.9, 0.045, 0.0, None, "RAINY30", "Announce the monsoon sale", "All subscribed customers"),
    ("EM-HANDLOOMDAY", "Email: Handloom Day", "email", D(2026, 8, 6), D(2026, 8, 9), 350, 0.9, 0.035, 0.0, ("Handloom Shirts",), "HANDLOOMDAY20", "Handloom Day story + offer", "All subscribed customers"),
    ("EM-LINEN15", "Email: linen clearance", "email", LINEN_DISCOUNT[0], D(2026, 9, 4), 350, 0.9, 0.040, 0.0, ("Linen Shirts",), "LINEN15", "Clear overstocked linen", "Customers who bought shirts in the last year"),
    ("EM-JAMDANI-HERITAGE", "Email: Jamdani Heritage edit (premium)", "email", D(2026, 9, 18), D(2026, 9, 21), 160, 1.0, 0.075, 0.0, ("SH-JMD-007", "SH-JMD-008"), None, "Sell the premium Jamdani pieces", "Gold and platinum customers"),
    ("EM-NAVRATRI", "Email: Navratri kurtas", "email", D(2026, 10, 8), D(2026, 10, 11), 400, 0.9, 0.040, 0.0, ("Kurtas",), "NAVRATRI15", "Navratri", "All subscribed customers"),
    ("EM-FESTIVE20", "Email: Diwali sale", "email", D(2026, 10, 24), D(2026, 10, 27), 450, 0.9, 0.045, 0.0, None, "FESTIVE20", "Diwali sale announcement", "All subscribed customers"),
    ("EM-WINBACK-LAPSED", "Email: win-back for lapsed high-value customers", "email", D(2026, 10, 28), D(2026, 10, 31), 250, 1.0, 0.020, 0.0, None, None, "Re-activate lapsed gold/platinum customers", "Gold/platinum customers with no order in 45+ days"),
    ("WA-PAYDAY-JUN", "WhatsApp: payday weekend", "whatsapp", D(2026, 6, 1), D(2026, 6, 3), 300, 0.6, 0.050, 0.0, None, "PAYDAY12", "Payday reminder", "Opted-in customers"),
    ("WA-RAINY30", "WhatsApp: Monsoon Mega Sale", "whatsapp", D(2026, 8, 13), D(2026, 8, 15), 300, 0.6, 0.050, 0.0, None, "RAINY30", "Sale reminder", "Opted-in customers"),
    ("WA-REENGAGE-90D", "WhatsApp: re-engage 90-day lapsed", "whatsapp", D(2026, 9, 8), D(2026, 9, 10), 280, 0.6, 0.030, 0.0, None, None, "Re-engage customers with no order in 90 days", "Opted-in customers, lapsed 90+ days"),
    ("WA-NAVRATRI", "WhatsApp: Navratri", "whatsapp", D(2026, 10, 10), D(2026, 10, 12), 300, 0.6, 0.050, 0.0, ("Kurtas",), "NAVRATRI15", "Navratri", "Opted-in customers"),
    ("WA-DIWALI", "WhatsApp: Diwali countdown", "whatsapp", D(2026, 10, 30), D(2026, 11, 1), 320, 0.6, 0.050, 0.0, None, "FESTIVE20", "Diwali", "Opted-in customers"),
]
CTR = {"paid_search": 0.052, "instagram": 0.011, "influencer": 0.013, "retargeting": 0.007, "marketplace": 0.016,
       "organic_search": 0.031, "email": 0.028, "whatsapp": 0.060}
CHANNEL_ACQ = {"paid_search": "google", "organic_search": "google", "instagram": "instagram", "influencer": "instagram",
               "retargeting": "facebook", "marketplace": "marketplace", "email": "direct", "whatsapp": "whatsapp"}

RETURN_REASONS = ["size_issue", "changed_mind", "quality", "damaged_in_transit", "wrong_item", "late_delivery", "not_as_pictured"]
RETURN_BASE_P = [0.44, 0.22, 0.11, 0.06, 0.04, 0.06, 0.07]
HOUR_W = [0.4, 0.2, 0.1, 0.1, 0.1, 0.2, 0.5, 1.0, 1.6, 2.2, 2.8, 3.2, 3.6, 3.8, 3.6, 3.4, 3.4, 3.8, 4.4, 5.2, 6.0, 6.4, 5.4, 2.8]
