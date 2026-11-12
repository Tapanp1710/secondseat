#!/usr/bin/env python
"""SecondSeat synthetic data generator.

Builds a day-by-day simulation of a FICTIONAL Indian direct-to-consumer apparel
company ("Saanjh Threads Pvt. Ltd. (Simulated)") and loads it into the `ss`
schema with COPY.  Everything is deterministic for a given --seed: all
randomness comes from numpy Generators derived from that seed, and no wall
clock or Python hash() is used.

    python database/seed/generate.py --database-url URL [--seed 20261110]
        [--start 2026-05-15] [--as-of 2026-11-10] [--reset]

ALL DATA PRODUCED HERE IS SYNTHETIC.  It is not real-world data.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
import time
from collections import defaultdict, deque

import numpy as np

GENERATOR_VERSION = "1.0.0"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
D = dt.date

ORG_NAME = "Saanjh Threads Pvt. Ltd. (Simulated)"
ORG_TAGLINE = "Everyday Indian wear, woven for how you actually live."
BANNER = "SIMULATED DEMO ORGANISATION — ALL BUSINESS DATA IS SYNTHETIC."

HERO_SKU = "SKU-SHR-LIN-001"
# Opening stock of the hero SKU.  It is the one free "phase" parameter used to
# anchor the demo scenario (see docs/SYNTHETIC_DATA_PROVENANCE.md); found with
# `generate.py --tune-hero`.
HERO_INIT_STOCK = 190

# Line / order state codes
L_PEND, L_RES, L_BACK, L_LOST, L_CANC, L_DISP = 0, 1, 2, 3, 4, 5

# ───────────────────────── static reference data ─────────────────────────
CITIES = [
    ("Mumbai", "Maharashtra", "metro", 9), ("Delhi", "Delhi", "metro", 9),
    ("Bengaluru", "Karnataka", "metro", 9), ("Hyderabad", "Telangana", "metro", 6),
    ("Chennai", "Tamil Nadu", "metro", 6), ("Kolkata", "West Bengal", "metro", 5),
    ("Pune", "Maharashtra", "metro", 5), ("Ahmedabad", "Gujarat", "metro", 4),
    ("Jaipur", "Rajasthan", "tier2", 3), ("Lucknow", "Uttar Pradesh", "tier2", 3),
    ("Chandigarh", "Chandigarh", "tier2", 2), ("Kochi", "Kerala", "tier2", 3),
    ("Indore", "Madhya Pradesh", "tier2", 2.5), ("Nagpur", "Maharashtra", "tier2", 2),
    ("Surat", "Gujarat", "tier2", 3), ("Coimbatore", "Tamil Nadu", "tier2", 2.5),
    ("Bhubaneswar", "Odisha", "tier2", 2), ("Patna", "Bihar", "tier2", 2),
    ("Vadodara", "Gujarat", "tier2", 2), ("Visakhapatnam", "Andhra Pradesh", "tier2", 2),
    ("Bhopal", "Madhya Pradesh", "tier2", 2), ("Thiruvananthapuram", "Kerala", "tier2", 1.5),
    ("Mysuru", "Karnataka", "tier2", 1.5), ("Guwahati", "Assam", "remote", 1.5),
    ("Dehradun", "Uttarakhand", "remote", 1.2), ("Ranchi", "Jharkhand", "remote", 1.2),
    ("Raipur", "Chhattisgarh", "remote", 1.2), ("Srinagar", "Jammu and Kashmir", "remote", 0.6),
    ("Shillong", "Meghalaya", "remote", 0.4), ("Panaji", "Goa", "remote", 0.8),
]
FIRST = ["Aarav", "Vivaan", "Aditya", "Arjun", "Rohan", "Karan", "Siddharth", "Kabir", "Ishaan", "Rahul",
         "Amit", "Vikram", "Nikhil", "Pranav", "Manish", "Sandeep", "Harish", "Imran", "Faisal", "Gurpreet",
         "Ananya", "Diya", "Isha", "Kavya", "Meera", "Neha", "Pooja", "Priya", "Riya", "Sneha",
         "Shruti", "Swati", "Tanvi", "Divya", "Lakshmi", "Anjali", "Aisha", "Fatima", "Simran", "Harpreet",
         "Radhika", "Nandini", "Sunita", "Rekha", "Geeta", "Bhavna", "Kriti", "Mansi", "Pallavi", "Deepika"]
LAST = ["Sharma", "Verma", "Gupta", "Singh", "Patel", "Shah", "Mehta", "Iyer", "Nair", "Menon",
        "Reddy", "Rao", "Naidu", "Pillai", "Das", "Banerjee", "Chatterjee", "Ghosh", "Sen", "Bose",
        "Joshi", "Kulkarni", "Deshmukh", "Patil", "Pawar", "Khan", "Ansari", "Qureshi", "Siddiqui", "Mirza",
        "Kapoor", "Malhotra", "Chopra", "Arora", "Bhatia", "Sethi", "Ahluwalia", "Kaur", "Gill", "Dhillon",
        "Mishra", "Tiwari", "Yadav", "Pandey", "Dubey", "Agarwal", "Jain", "Bansal", "Subramanian", "Krishnan"]
COLORS = ["Indigo", "Sand", "Olive", "Rust", "Ivory", "Charcoal", "Sage", "Mustard", "Teal", "Maroon", "Coral",
          "Navy", "Blush", "Saffron", "Forest", "Slate", "Terracotta", "Lilac", "Ecru", "Cobalt", "Emerald",
          "Wine", "Peach", "Mint", "Ash", "Turmeric", "Aqua", "Bottle Green", "Mauve", "Camel"]

EMPLOYEES = [
    (1, "Meera Raghavan", "Chief Executive Officer", "Leadership"),
    (2, "Vikram Sethi", "Chief Operating Officer", "Leadership"),
    (3, "Anjali Deshpande", "Chief Financial Officer", "Finance"),
    (4, "Rohan Mehta", "Head of Merchandising", "Merchandising"),
    (5, "Priya Nambiar", "Senior Merchandiser, Shirts & Trousers", "Merchandising"),
    (6, "Kabir Ahluwalia", "Merchandiser, Ethnic Wear", "Merchandising"),
    (7, "Sunita Bhatt", "Category Planner", "Merchandising"),
    (8, "Arjun Pillai", "Head of Supply Chain", "Supply Chain"),
    (9, "Lakshmi Narayanan", "Procurement Manager", "Supply Chain"),
    (10, "Imran Qureshi", "Inventory Planner", "Supply Chain"),
    (11, "Deepa Kulkarni", "Supplier Quality Lead", "Supply Chain"),
    (12, "Suresh Yadav", "Warehouse Operations Manager", "Operations"),
    (13, "Farah Siddiqui", "Logistics & Carrier Manager", "Operations"),
    (14, "Manoj Tiwari", "Fulfilment Supervisor", "Operations"),
    (15, "Neha Kapoor", "Head of Marketing", "Marketing"),
    (16, "Aditya Rao", "Performance Marketing Manager", "Marketing"),
    (17, "Ishita Sen", "Brand & Content Lead", "Marketing"),
    (18, "Tanvi Joshi", "CRM & Loyalty Manager", "Marketing"),
    (19, "Rahul Verma", "Head of Customer Experience", "Customer Experience"),
    (20, "Pooja Menon", "Support Team Lead", "Customer Experience"),
    (21, "Karthik Subramanian", "Returns & Quality Analyst", "Customer Experience"),
    (22, "Sana Mirza", "Finance Controller", "Finance"),
    (23, "Gaurav Malhotra", "FP&A Analyst", "Finance"),
    (24, "Nandini Iyer", "Accounts Payable Lead", "Finance"),
    (25, "Harsh Vardhan", "Chief of Staff", "Leadership"),
]
EMP = {e[0]: e for e in EMPLOYEES}
EMP_BY_DEPT = defaultdict(list)
for _e in EMPLOYEES:
    EMP_BY_DEPT[_e[3]].append(_e[0])

# id, code, name, city, state, speciality, base_lead, onboarded, p_late by month (May..Nov), mean delay
SUPPLIERS = [
    (1, "KAV", "Kaveri Weaves", "Erode", "Tamil Nadu", "Linen and cotton shirting, slub yarns", 14, D(2023, 6, 12), [.10, .10, .25, .50, .55, .58, .55], 7.5),
    (2, "NAR", "Narmada Textiles", "Surat", "Gujarat", "Cotton, rayon and linen-blend fabrics", 12, D(2024, 2, 5), [.08] * 7, 2.5),
    (3, "TKN", "Tiruppur Knit Co", "Tiruppur", "Tamil Nadu", "Cotton knits and jersey tops", 10, D(2022, 11, 20), [.10, .10, .12, .12, .12, .14, .14], 3),
    (4, "JBP", "Jaipur Block Prints", "Jaipur", "Rajasthan", "Hand block-printed kurtas and sets", 12, D(2023, 3, 1), [.28, .24, .20, .16, .12, .10, .10], 4),
    (5, "BSL", "Bhagalpur Silk Looms", "Bhagalpur", "Bihar", "Tussar and mulberry silk sarees", 18, D(2023, 8, 10), [.14] * 7, 5),
    (6, "VBH", "Varanasi Brocade House", "Varanasi", "Uttar Pradesh", "Banarasi brocade sarees and dupattas", 20, D(2023, 1, 15), [.15, .15, .15, .16, .18, .20, .22], 5),
    (7, "LDW", "Ludhiana Denimworks", "Ludhiana", "Punjab", "Denim shirts and trousers", 12, D(2022, 9, 5), [.12] * 7, 3),
    (8, "KHC", "Kolkata Handloom Collective", "Kolkata", "West Bengal", "Cotton handloom sarees", 16, D(2023, 5, 22), [.13] * 7, 4),
    (9, "SRM", "Surat Rayon Mills", "Surat", "Gujarat", "Rayon dresses", 11, D(2024, 1, 18), [.12] * 7, 3),
    (10, "ECM", "Erode Cotton Mills", "Erode", "Tamil Nadu", "Combed cotton shirting", 10, D(2022, 7, 30), [.09] * 7, 3),
    (11, "LCA", "Lucknow Chikan Arts", "Lucknow", "Uttar Pradesh", "Chikankari kurtas", 15, D(2023, 10, 9), [.16] * 7, 4),
    (12, "PLW", "Panipat Loom Works", "Panipat", "Haryana", "Cotton trousers and chinos", 9, D(2022, 12, 12), [.08] * 7, 2.5),
    (13, "AKU", "Ahmedabad Khadi Udyog", "Ahmedabad", "Gujarat", "Khadi cotton fabrics and garments", 14, D(2024, 4, 3), [.15] * 7, 4),
    (14, "LAH", "Ludhiana Apparel Hub", "Ludhiana", "Punjab", "Tops and ready-to-wear", 10, D(2023, 7, 19), [.11] * 7, 3),
    (15, "MTF", "Mumbai Trims & Finishing", "Mumbai", "Maharashtra", "Ethnic set finishing and embroidery", 13, D(2024, 6, 25), [.14] * 7, 4),
    (16, "CBF", "Coimbatore Fabrics", "Coimbatore", "Tamil Nadu", "Cotton and linen trousers", 11, D(2023, 9, 14), [.10] * 7, 3),
]
SUP = {s[0]: s for s in SUPPLIERS}
SID = {s[2]: s[0] for s in SUPPLIERS}
KAVERI, NARMADA, SURAT_RAYON = 1, 2, 9

# category, code, fabric, fcode, n, [(supplier name, count)], price lo, hi
CATALOG = [
    ("Shirts", "SHR", "linen", "LIN", 10, [("Kaveri Weaves", 10)], 1799, 2699),
    ("Shirts", "SHR", "cotton", "COT", 12, [("Kaveri Weaves", 12)], 1299, 2199),
    ("Shirts", "SHR", "denim", "DEN", 6, [("Ludhiana Denimworks", 6)], 1599, 2499),
    ("Kurtas", "KUR", "cotton", "COT", 14, [("Jaipur Block Prints", 8), ("Lucknow Chikan Arts", 6)], 799, 1899),
    ("Kurtas", "KUR", "khadi", "KHA", 8, [("Ahmedabad Khadi Udyog", 8)], 1199, 2199),
    ("Kurtas", "KUR", "rayon", "RAY", 8, [("Jaipur Block Prints", 8)], 899, 1699),
    ("Kurtas", "KUR", "linen", "LIN", 4, [("Narmada Textiles", 4)], 1399, 2199),
    ("Dresses", "DRS", "rayon", "RAY", 16, [("Surat Rayon Mills", 16)], 1199, 2899),
    ("Dresses", "DRS", "cotton", "COT", 10, [("Narmada Textiles", 10)], 1299, 3199),
    ("Trousers", "TRS", "cotton", "COT", 12, [("Panipat Loom Works", 12)], 999, 1899),
    ("Trousers", "TRS", "linen", "LIN", 8, [("Kaveri Weaves", 4), ("Coimbatore Fabrics", 4)], 1399, 2299),
    ("Trousers", "TRS", "denim", "DEN", 8, [("Ludhiana Denimworks", 8)], 1499, 2299),
    ("Sarees", "SAR", "silk", "SIL", 18, [("Bhagalpur Silk Looms", 8), ("Varanasi Brocade House", 10)], 3499, 6999),
    ("Sarees", "SAR", "cotton", "COT", 14, [("Kolkata Handloom Collective", 14)], 1299, 2999),
    ("Sarees", "SAR", "khadi", "KHA", 6, [("Ahmedabad Khadi Udyog", 6)], 1599, 2999),
    ("Dupattas", "DUP", "cotton", "COT", 8, [("Jaipur Block Prints", 8)], 499, 1199),
    ("Dupattas", "DUP", "silk", "SIL", 6, [("Varanasi Brocade House", 6)], 1999, 3499),
    ("Dupattas", "DUP", "khadi", "KHA", 4, [("Ahmedabad Khadi Udyog", 4)], 699, 1799),
    ("Tops", "TOP", "cotton", "COT", 16, [("Tiruppur Knit Co", 16)], 499, 1299),
    ("Tops", "TOP", "rayon", "RAY", 10, [("Ludhiana Apparel Hub", 10)], 599, 1499),
    ("Tops", "TOP", "linen", "LIN", 6, [("Kaveri Weaves", 6)], 799, 1499),
    ("Ethnic Sets", "ETH", "cotton", "COT", 12, [("Jaipur Block Prints", 12)], 1999, 3999),
    ("Ethnic Sets", "ETH", "silk", "SIL", 12, [("Varanasi Brocade House", 6), ("Mumbai Trims & Finishing", 6)], 4499, 6999),
    ("Ethnic Sets", "ETH", "rayon", "RAY", 8, [("Mumbai Trims & Finishing", 8)], 1999, 3499),
]
CAT_WEIGHT = {"Shirts": 1.3, "Kurtas": 1.25, "Dresses": 0.8, "Trousers": 0.9, "Sarees": 0.7,
              "Dupattas": 0.6, "Tops": 1.2, "Ethnic Sets": 0.8}
ETHNIC = ("Kurtas", "Sarees", "Dupattas", "Ethnic Sets")
GARMENT = {"Shirts": ["Slub", "Relaxed", "Mandarin Collar", "Cuban Collar", "Check", "Pinstripe", "Oxford", "Chambray", "Textured", "Camp Collar"],
           "Kurtas": ["Straight", "A-Line", "Angrakha", "Pintuck", "Block Print", "Chikankari", "Yoke", "Kalidar"],
           "Dresses": ["Tiered Maxi", "Wrap", "Smocked", "Fit-and-Flare", "Shirt", "Midi", "Tie-Waist"],
           "Trousers": ["Tapered", "Straight", "Pleated", "Cargo", "Wide-Leg", "Cropped", "Drawstring"],
           "Sarees": ["Zari Border", "Ikat", "Jamdani", "Kantha", "Banarasi", "Tussar", "Handloom", "Mulmul", "Bandhani"],
           "Dupattas": ["Phulkari", "Bandhani", "Block Print", "Gota Patti", "Ikat", "Embroidered"],
           "Tops": ["Boxy", "Peplum", "Crop", "Tie-Front", "Smocked", "Kurti", "Ruffle Sleeve", "Wrap"],
           "Ethnic Sets": ["Kurta-Palazzo", "Anarkali", "Sharara", "Co-ord", "Kurta-Pant", "Gharara"]}
NOUN = {"Shirts": "Shirt", "Kurtas": "Kurta", "Dresses": "Dress", "Trousers": "Trousers", "Sarees": "Saree",
        "Dupattas": "Dupatta", "Tops": "Top", "Ethnic Sets": "Set"}

# name, start, end, pct, scope category, fabrics (None = all), planned uplift multiplier, owner, planned (for expectations)
# `uplift` is the true demand multiplier used by the simulator.
PROMOS = [
    ("Summer Cotton Clearout", D(2026, 5, 18), D(2026, 5, 24), 20, "Tops", None, 1.65, 16),
    ("Weekend Flash Sale", D(2026, 5, 29), D(2026, 5, 31), 15, None, None, 1.07, 16),
    ("Kurta Season Opener", D(2026, 6, 5), D(2026, 6, 14), 15, "Kurtas", None, 1.5, 15),
    ("Dress Days", D(2026, 6, 19), D(2026, 6, 28), 25, "Dresses", None, 1.12, 15),
    ("Payday Sale", D(2026, 6, 30), D(2026, 7, 2), 10, None, None, 1.06, 16),
    ("Denim Fortnight", D(2026, 7, 3), D(2026, 7, 12), 20, "Trousers", ("denim",), 1.75, 15),
    ("Mid-Year Saree Edit", D(2026, 7, 10), D(2026, 7, 19), 18, "Sarees", None, 1.5, 15),
    ("Monsoon Kurta Mela", D(2026, 7, 17), D(2026, 7, 23), 15, "Kurtas", None, 1.4, 15),
    ("Dupatta Duo", D(2026, 7, 24), D(2026, 7, 30), 10, "Dupattas", None, 1.3, 17),
    ("Rakhi Ethnic Gifting", D(2026, 8, 2), D(2026, 8, 9), 12, "Ethnic Sets", None, 1.6, 15),
    ("Monsoon Linen Fest", D(2026, 8, 3), D(2026, 8, 17), 30, "Shirts", ("linen",), 2.55, 15),
    ("Independence Day Sale", D(2026, 8, 13), D(2026, 8, 15), 15, None, None, 1.2, 16),
    ("Onam Kasavu Saree Fest", D(2026, 8, 20), D(2026, 8, 30), 15, "Sarees", None, 1.9, 15),
    ("Khadi Kurta Fest", D(2026, 9, 1), D(2026, 9, 7), 20, "Kurtas", ("khadi",), 1.6, 17),
    ("Tops Week", D(2026, 9, 4), D(2026, 9, 10), 25, "Tops", None, 1.12, 16),
    ("Trouser Reset", D(2026, 9, 12), D(2026, 9, 20), 15, "Trousers", None, 1.45, 15),
    ("Back-to-Office Shirts", D(2026, 9, 14), D(2026, 9, 22), 15, "Shirts", ("cotton", "denim"), 1.75, 15),
    ("Silk Saree Early Bird", D(2026, 9, 24), D(2026, 10, 3), 10, "Sarees", ("silk",), 1.35, 15),
    ("Linen Trouser Season-End", D(2026, 9, 26), D(2026, 10, 2), 25, "Trousers", ("linen",), 1.55, 15),
    ("Festive Early Access", D(2026, 10, 1), D(2026, 10, 3), 10, None, None, 1.2, 16),
    ("Navratri Festive Edit", D(2026, 10, 5), D(2026, 10, 19), 20, "Ethnic Sets", None, 2.1, 15),
    ("Navratri Kurta Carnival", D(2026, 10, 5), D(2026, 10, 19), 15, "Kurtas", None, 1.8, 15),
    ("Dandiya Dresses", D(2026, 10, 6), D(2026, 10, 13), 20, "Dresses", None, 1.5, 15),
    ("Dupatta Festive Combo", D(2026, 10, 20), D(2026, 10, 30), 10, "Dupattas", None, 1.35, 17),
    ("Diwali Dhamaka Sarees", D(2026, 10, 26), D(2026, 11, 7), 15, "Sarees", None, 1.6, 15),
    ("Diwali Ethnic Sets", D(2026, 10, 28), D(2026, 11, 6), 18, "Ethnic Sets", None, 1.7, 15),
    ("Winter Shirts Preview", D(2026, 11, 2), D(2026, 11, 8), 12, "Shirts", ("cotton", "denim"), 1.3, 16),
]
LINEN_FEST = "Monsoon Linen Fest"

CARRIERS = [  # name, share, late prob, fail prob
    ("Delhivery", 0.34, 0.09, 0.030), ("BlueDart", 0.18, 0.05, 0.015), ("Ecom Express", 0.20, 0.12, 0.035),
    ("Xpressbees", 0.17, 0.16, 0.045), ("Shadowfax", 0.11, 0.14, 0.040),
]
SLA = {"metro": 3, "tier2": 5, "remote": 7}
RETURN_REASONS = ["size_fit", "changed_mind", "not_as_pictured", "quality_defect", "wrong_item", "damaged_in_transit", "late_delivery"]
RETURN_CAT_MULT = {"Shirts": 1.0, "Kurtas": 0.85, "Dresses": 1.55, "Trousers": 1.4, "Sarees": 0.6, "Dupattas": 0.55, "Tops": 1.2, "Ethnic Sets": 0.9}
RETURN_BASE = 0.050
LOST_P = 0.55
HOUR_W = np.array([1, 1, 2, 3, 3, 4, 4, 4, 4, 5, 6, 7, 8, 8, 9, 10, 7, 3], dtype=float)  # hours 6..23
HOUR_W = HOUR_W / HOUR_W.sum()


def day_ts(start: dt.date, t: int, sec: int) -> dt.datetime:
    d = start + dt.timedelta(days=t)
    return dt.datetime(d.year, d.month, d.day, tzinfo=IST) + dt.timedelta(seconds=int(sec))


def tri(d: dt.date, peak: dt.date, up: int, down: int, amp: float) -> float:
    x = (d - peak).days
    if -up <= x <= 0:
        return amp * (up + x) / up if up else amp
    if 0 < x <= down:
        return amp * (1 - x / down)
    return 0.0


def festival_mult(cat: str, d: dt.date) -> float:
    m = 1.0
    eth = cat in ETHNIC
    if eth:
        m += tri(d, D(2026, 8, 9), 8, 2, 0.45)
    if cat == "Shirts":
        m += tri(d, D(2026, 8, 9), 6, 1, 0.12)
    if cat == "Sarees":
        m += tri(d, D(2026, 8, 26), 7, 3, 0.7)
    elif cat == "Kurtas":
        m += tri(d, D(2026, 8, 26), 6, 2, 0.25)
    # Navratri 11-19 Oct: ramp from 4th, plateau, short tail
    nav_amp = {"Sarees": 0.55, "Kurtas": 0.75, "Ethnic Sets": 0.9, "Dupattas": 0.6, "Dresses": 0.25, "Tops": 0.1}.get(cat, 0.0)
    if nav_amp:
        if D(2026, 10, 4) <= d < D(2026, 10, 11):
            m += nav_amp * (d - D(2026, 10, 3)).days / 8
        elif D(2026, 10, 11) <= d <= D(2026, 10, 19):
            m += nav_amp
        elif D(2026, 10, 19) < d <= D(2026, 10, 22):
            m += nav_amp * (D(2026, 10, 23) - d).days / 4
    # Diwali 8 Nov
    dw = {"Sarees": 1.1, "Kurtas": 0.9, "Ethnic Sets": 1.2, "Dupattas": 0.9, "Dresses": 0.3, "Tops": 0.15, "Shirts": 0.10, "Trousers": 0.1}.get(cat, 0.0)
    m += tri(d, D(2026, 11, 8), 14, 0, dw)
    if d > D(2026, 11, 8) and eth:
        m *= 0.7
    return m


def month_idx(d: dt.date) -> int:
    return min(6, max(0, (d.year - 2026) * 12 + d.month - 5))


class Prod:
    __slots__ = ("id", "sku", "name", "cat", "fabric", "sup", "cost", "price", "rate", "rate_u", "life",
                 "launched", "rp_s", "rq", "slow", "hero", "dual", "init", "safety")


class Order:
    __slots__ = ("g", "oid", "no", "day", "sec", "cust", "chan", "l0", "l1", "unres", "ready_t", "elig_t",
                 "cancel_t", "status", "disp_t", "ship", "had_back", "promo", "wholesale", "cancel_day")


# ───────────────────────── world construction ─────────────────────────
def build_world(seed: int, start: dt.date, as_of: dt.date, hero_init: int):
    ss = np.random.SeedSequence(seed)
    r_cat, r_cust, r_dem, r_ord, r_sup, r_misc = [np.random.default_rng(s) for s in ss.spawn(6)]
    T = (as_of - start).days + 1
    days = [start + dt.timedelta(days=i) for i in range(T)]

    # products
    prods: list[Prod] = []
    used_names = set()
    counters = defaultdict(int)
    pid = 0
    for cat, ccode, fab, fcode, n, splits, lo, hi in CATALOG:
        sup_list = []
        for sname, cnt in splits:
            sup_list += [SID[sname]] * cnt
        for k in range(n):
            pid += 1
            counters[(ccode, fcode)] += 1
            p = Prod()
            p.id = pid
            p.sku = f"SKU-{ccode}-{fcode}-{counters[(ccode, fcode)]:03d}"
            p.cat, p.fabric, p.sup = cat, fab, sup_list[k]
            p.hero = p.sku == HERO_SKU
            if p.hero:
                p.name = "Indigo Slub Linen Shirt"
            elif p.sku == "SKU-SHR-LIN-002":
                p.name = "Sand Relaxed Linen Shirt"
            elif p.sku == "SKU-SHR-LIN-003":
                p.name = "Olive Camp Collar Linen Shirt"
            else:
                for _ in range(50):
                    col = COLORS[int(r_cat.integers(len(COLORS)))]
                    ds = GARMENT[cat][int(r_cat.integers(len(GARMENT[cat])))]
                    if cat == "Sarees":
                        nm = f"{col} {ds} {fab.title()} Saree"
                    elif cat == "Ethnic Sets":
                        nm = f"{col} {ds} {fab.title()} Set"
                    elif cat == "Dresses":
                        nm = f"{col} {ds} {fab.title()} Dress"
                    else:
                        nm = f"{col} {ds} {fab.title()} {NOUN[cat]}"
                    if nm not in used_names:
                        break
                else:
                    nm = f"{nm} {pid}"
                p.name = nm
            used_names.add(p.name)
            price = float(int(r_cat.integers(lo, hi + 1)) // 100 * 100 + 99) if hi - lo > 100 else float(lo)
            price = min(max(price, 499.0), 6999.0)
            if p.hero:
                price = 2199.0
            p.price = price
            p.cost = round(price * float(r_cat.uniform(0.35, 0.55)), 2)
            if p.hero:
                p.cost = 858.0
            u = float(r_cat.random())
            p.life = "core" if u < 0.62 else ("seasonal" if u < 0.82 else ("new" if u < 0.91 else "clearance"))
            if p.hero:
                p.life = "core"
            if p.life == "new":
                p.launched = D(2026, 3, 1) + dt.timedelta(days=int(r_cat.integers(0, 70)))
            else:
                p.launched = D(2024, 1, 1) + dt.timedelta(days=int(r_cat.integers(0, 800)))
            pop = float(np.exp(r_cat.normal(0, 0.8)))
            pop = min(pop, 4.0)
            p.slow = bool(r_cat.random() < 0.14) or p.life == "clearance"
            p.rate = pop * CAT_WEIGHT[cat] * (0.18 if p.slow else 1.0)
            p.dual = (p.sup == KAVERI and not p.hero and (fab == "linen"))
            p.safety = 6.0
            prods.append(p)
    N = len(prods)
    # hero / hero-adjacent rates
    for p in prods:
        if p.hero:
            p.rate = 9.9
            p.safety = 0.9
            p.slow = False
        elif p.sku == "SKU-SHR-LIN-002":
            p.rate, p.slow = 5.0, False
        elif p.sku == "SKU-SHR-LIN-003":
            p.rate, p.slow = 3.6, False
    # scale the non-hero total
    heroes = {"SKU-SHR-LIN-001", "SKU-SHR-LIN-002", "SKU-SHR-LIN-003"}
    tot_other = sum(p.rate for p in prods if p.sku not in heroes)
    scale = 172.0 / tot_other
    for p in prods:
        if p.sku not in heroes:
            p.rate *= scale
        p.rate_u = p.rate * 1.1
    # supplier-dependent reorder parameters + opening stock
    for p in prods:
        lead = SUP[p.sup][6]
        if p.sup == KAVERI and p.life == "clearance":
            pass
        if p.hero:
            cover = 42
        elif p.sup == KAVERI:
            cover = 40 if p.rate_u > 3 else 55
        else:
            cover = 70 if p.rate_u > 3 else 110
        p.rq = int(max(30, math.ceil(p.rate_u * cover / 10) * 10))
        mult = float(r_cat.uniform(25, 55))
        if p.life == "clearance":
            mult = float(r_cat.uniform(320, 520))
        elif p.slow and r_cat.random() < 0.45:
            mult = float(r_cat.uniform(110, 260))
        p.init = int(math.ceil(p.rate_u * mult))
        if p.hero:
            p.init = hero_init
        p.rp_s = int(math.ceil(p.rate_u * (lead + p.safety)))

    # customers
    NC = 6000
    cw = np.array([c[3] for c in CITIES], dtype=float)
    cw /= cw.sum()
    cust = []
    seg_u = r_cust.random(NC)
    for i in range(NC):
        cc = CITIES[int(r_cust.choice(len(CITIES), p=cw))]
        u = seg_u[i]
        if u < 0.013:
            seg = "wholesale"
        elif u < 0.013 + 0.27:
            seg = "new"
        elif u < 0.013 + 0.27 + 0.12:
            seg = "loyal"
        else:
            seg = "repeat"
        if seg == "new":
            acq = D(2026, 3, 1) + dt.timedelta(days=int(r_cust.integers(0, (as_of - D(2026, 3, 1)).days + 1)))
        elif seg == "wholesale":
            acq = D(2023, 1, 1) + dt.timedelta(days=int(r_cust.integers(0, 1000)))
        else:
            acq = D(2022, 6, 1) + dt.timedelta(days=int(r_cust.integers(0, (D(2026, 3, 1) - D(2022, 6, 1)).days)))
        name = f"{FIRST[int(r_cust.integers(len(FIRST)))]} {LAST[int(r_cust.integers(len(LAST)))]}"
        if seg == "wholesale":
            name = f"{LAST[int(r_cust.integers(len(LAST)))]} {['Retail', 'Boutique', 'Fashions', 'Garments', 'Emporium'][int(r_cust.integers(5))]}"
        chn = ["web", "app", "marketplace", "instagram", "referral", "google_ads"][int(r_cust.choice(6, p=[.3, .2, .2, .13, .07, .10]))]
        if seg == "wholesale":
            chn = "wholesale_enquiry"
        cust.append((i + 1, f"CU-{i + 1:06d}", name, cc[0], cc[1], seg, acq, chn, cc[2]))
    world = dict(seed=seed, start=start, as_of=as_of, T=T, days=days, prods=prods, cust=cust, N=N,
                 r_dem=r_dem, r_ord=r_ord, r_sup=r_sup, r_misc=r_misc)
    return world


def demand_matrix(W):
    """Expected lines per product-day (lam) plus promo bookkeeping."""
    prods, T, days, N = W["prods"], W["T"], W["days"], W["N"]
    start = W["start"]
    rng = W["r_dem"]
    wk = {0: 0.95, 1: 0.95, 2: 0.95, 3: 0.97, 4: 1.05, 5: 1.2, 6: 1.15}
    day_eff = np.exp(rng.normal(0, 0.10, T))
    promo_pct = np.zeros((N, T))
    promo_idx = np.full((N, T), -1, dtype=int)
    promo_up = np.ones((N, T))
    hang = np.ones((N, T))
    for k, (name, s, e, pct, scope, fabs, up, owner) in enumerate(PROMOS):
        for p in prods:
            if scope is not None and p.cat != scope:
                continue
            if fabs is not None and p.fabric not in fabs:
                continue
            for t in range(max(0, (s - start).days), min(T, (e - start).days + 1)):
                if pct > promo_pct[p.id - 1, t]:
                    promo_pct[p.id - 1, t] = pct
                    promo_idx[p.id - 1, t] = k
                    promo_up[p.id - 1, t] = up
            if up >= 1.4:
                for t in range(max(0, (e - start).days + 1), min(T, (e - start).days + 8)):
                    hang[p.id - 1, t] = min(hang[p.id - 1, t], 0.82)
    lam = np.zeros((N, T))
    for p in prods:
        for t, d in enumerate(days):
            f = festival_mult(p.cat, d)
            w = wk[d.weekday()]
            lam[p.id - 1, t] = p.rate * w * f * promo_up[p.id - 1, t] * hang[p.id - 1, t] * day_eff[t]
            if p.life == "new":
                age = (d - p.launched).days
                lam[p.id - 1, t] *= min(1.0, 0.55 + age / 120.0)
    counts = rng.poisson(lam)
    return lam, counts, promo_pct, promo_idx


def gen_orders(W, counts, promo_pct, promo_idx):
    """Pre-generate every potential order (before stock constraints)."""
    rng = W["r_ord"]
    T, N, days, prods, cust = W["T"], W["N"], W["days"], W["prods"], W["cust"]
    hero_id = next(p.id for p in prods if p.hero)
    cseg = np.array([c[5] for c in cust])
    cacq = [c[6] for c in cust]
    cw_base = np.where(cseg == "new", 1.0, np.where(cseg == "repeat", 3.0, np.where(cseg == "loyal", 8.0, 0.0)))
    wh_idx = np.nonzero(cseg == "wholesale")[0]
    acq_ord = np.array([a.toordinal() for a in cacq])
    LP, LQ, LO = [], [], []
    O_day, O_sec, O_cust, O_chan, O_wh = [], [], [], [], []
    O_l0, O_l1 = [], []
    day_orders = [[] for _ in range(T)]
    sizes_p = np.array([0.40, 0.35, 0.17, 0.08])
    chan_names = ["web", "app", "marketplace"]
    chan_p = [0.46, 0.28, 0.26]
    g = 0
    for t in range(T):
        d = days[t]
        idx = np.nonzero(counts[:, t])[0]
        prod_arr = np.repeat(idx, counts[idx, t])
        n = len(prod_arr)
        if n == 0:
            continue
        prod_arr = prod_arr[rng.permutation(n)]
        szs = rng.choice(4, size=n, p=sizes_p) + 1
        groups, pos = [], 0
        for s in szs:
            if pos >= n:
                break
            groups.append(prod_arr[pos:pos + s])
            pos += s
        m = len(groups)
        hours = rng.choice(len(HOUR_W), size=m, p=HOUR_W) + 6
        secs = hours * 3600 + rng.integers(0, 3600, m)
        order_ix = np.argsort(secs, kind="stable")
        w = cw_base * (acq_ord <= d.toordinal())
        cum = np.cumsum(w)
        picks = np.searchsorted(cum, rng.random(m) * cum[-1], side="right")
        picks = np.minimum(picks, len(cust) - 1)
        chans = rng.choice(3, size=m, p=chan_p)
        wh_u = rng.random(m)
        qtyu = rng.random(n)
        qpos = 0
        for oi in order_ix:
            prs = groups[oi]
            merged: dict[int, int] = {}
            for pr in prs:
                merged[int(pr)] = merged.get(int(pr), 0) + 1
            # quantity per line (mostly 1)
            lines = []
            for pr, c in merged.items():
                q = c
                if qtyu[min(qpos, n - 1)] < 0.09:
                    q += 1
                qpos += 1
                lines.append([pr, q])
            wh = bool(wh_u[oi] < 0.011 and not any(pr + 1 == hero_id for pr, _ in lines))
            if wh:
                for ln in lines:
                    ln[1] = int(ln[1] * rng.integers(6, 16))
            l0 = len(LP)
            for pr, q in lines:
                LP.append(pr)
                LQ.append(q)
                LO.append(g)
            O_l0.append(l0)
            O_l1.append(len(LP))
            O_day.append(t)
            O_sec.append(int(secs[oi]))
            if wh:
                O_cust.append(int(wh_idx[int(rng.integers(len(wh_idx)))]))
                O_chan.append("wholesale")
            else:
                O_cust.append(int(picks[oi]))
                O_chan.append(chan_names[int(chans[oi])])
            O_wh.append(wh)
            day_orders[t].append(g)
            g += 1
    G, L = g, len(LP)
    OU = rng.random((G, 14))
    LU = rng.random((L, 4))
    return dict(LP=LP, LQ=LQ, LO=LO, O_day=O_day, O_sec=O_sec, O_cust=O_cust, O_chan=O_chan, O_wh=O_wh,
                O_l0=O_l0, O_l1=O_l1, day_orders=day_orders, OU=OU, LU=LU, G=G, L=L)


# ───────────────────────── the day-by-day simulation ─────────────────────────
def simulate(W, GO, promo_pct, promo_idx):
    prods, T, N, days, start = W["prods"], W["T"], W["N"], W["days"], W["start"]
    cust = W["cust"]
    rng = W["r_sup"]
    KMAX = 60
    PO_U = rng.random((N, KMAX, 5))
    ADJ_U = rng.random((T, N, 4))
    LP, LQ, LO, OU, LU = GO["LP"], GO["LQ"], GO["LO"], GO["OU"], GO["LU"]
    on_hand = [p.init for p in prods]
    reserved = [0] * N
    inbound = [0] * N
    backlog_units = [0] * N
    backlog = [deque() for _ in range(N)]
    LS = [L_PEND] * GO["L"]
    po_count = [0] * N
    orders: list[Order] = []
    obyg: dict[int, Order] = {}
    arrivals = defaultdict(list)
    restock = defaultdict(list)
    dock_sched = defaultdict(list)
    cancel_sched = defaultdict(list)
    dock = deque()
    sale_mv = defaultdict(int)       # (p,t) -> units
    ret_mv = defaultdict(int)        # (p,t) -> units restocked
    adj_mv = []                      # (t,p,qty,kind)
    pos_list = []                    # purchase orders
    snaps = []
    lost_units = np.zeros((N, T), dtype=int)
    back_units_day = np.zeros((N, T), dtype=int)   # backlog units at end of day
    dock_len = [0] * T
    return_specs = []
    carrier_cum = np.cumsum([c[1] for c in CARRIERS])
    kav_acc = 0.0
    oid = 0
    oct1 = (D(2026, 10, 1) - start).days
    dual_from = (D(2026, 10, 1) - start).days

    def lead_now(sup, t):
        if sup == KAVERI and t >= oct1:
            return 10
        return SUP[sup][6]

    def fill_backlog(p, t):
        dq = backlog[p]
        while dq:
            li = dq[0]
            if LS[li] != L_BACK:
                dq.popleft()
                continue
            q = LQ[li]
            if on_hand[p] - reserved[p] >= q:
                dq.popleft()
                LS[li] = L_RES
                reserved[p] += q
                backlog_units[p] -= q
                o = obyg[LO[li]]
                o.unres -= 1
                if o.unres == 0 and o.status == "backordered":
                    set_ready(o, t)
            else:
                break

    def set_ready(o, t):
        o.ready_t = t
        o.status = "placed"
        u = OU[o.g, 4]
        if o.day == t:
            h = 0 if u < 0.45 else (1 if u < 0.92 else 2)
        else:
            h = 0 if u < 0.35 else 1
        o.elig_t = t + h
        dock_sched[t + h].append(o)

    def dispatch(o, t, k):
        g = o.g
        for li in range(o.l0, o.l1):
            if LS[li] == L_RES:
                p, q = LP[li], LQ[li]
                on_hand[p] -= q
                reserved[p] -= q
                LS[li] = L_DISP
                sale_mv[(p, t)] += q
        o.status = "shipped"
        o.disp_t = t
        d = days[t]
        pick_sec = 9 * 3600 + int(OU[g, 5] * 4 * 3600)
        ship_sec = pick_sec + 3600 + int(OU[g, 6] * 7200)
        ci = int(np.searchsorted(carrier_cum, OU[g, 7] * carrier_cum[-1], side="right"))
        ci = min(ci, len(CARRIERS) - 1)
        carrier = CARRIERS[ci]
        zone = cust[o.cust][8]
        sla = SLA[zone]
        wait = max(0, t - o.elig_t)
        pd = days[o.day]
        promised = pd + dt.timedelta(days=2 + sla + (2 if o.had_back else 0))
        pl = carrier[2] + 0.035 * min(wait, 6)
        if d.month in (7, 8, 9):
            pl += 0.03
        if D(2026, 10, 5) <= d <= D(2026, 11, 9):
            pl += 0.05
        base = max(1, sla - (1 if OU[g, 11] < 0.25 else 0))
        delay = 0
        if OU[g, 8] < pl:
            delay = 1 + int(min(OU[g, 8] / pl, 0.999) * 4)
        att = t + base + delay
        pf = carrier[3]
        if carrier[0] == "Xpressbees" and D(2026, 10, 12) <= days[min(att, T - 1)] <= D(2026, 10, 19):
            pf *= 3.2
        if D(2026, 10, 5) <= d <= D(2026, 11, 9):
            pf *= 1.4
        failed1 = bool(OU[g, 9] < pf)
        terminal = False
        final_t = att
        if failed1:
            if OU[g, 10] < 0.62:
                final_t = att + 2 + (1 if OU[g, 12] > 0.5 else 0)
            else:
                terminal = True
                final_t = None
        o.ship = dict(carrier=carrier[0], zone=zone, promised=promised, pick_sec=pick_sec, ship_sec=ship_sec,
                      disp_t=t, att=att, failed1=failed1, terminal=terminal, final_t=final_t,
                      deliv_sec=10 * 3600 + int(OU[g, 12] * 9.5 * 3600), delay=delay, wait=wait)
        # returns (only for delivered orders)
        if final_t is not None and final_t <= T - 1:
            late = days[final_t] > promised
            for li in range(o.l0, o.l1):
                if LS[li] != L_DISP:
                    continue
                p = LP[li]
                pr = prods[p]
                pret = RETURN_BASE * RETURN_CAT_MULT[pr.cat] * (1.9 if pr.sup == SURAT_RAYON else 1.0) * (1.25 if late else 1.0)
                if pr.sup == KAVERI and pr.fabric == "linen":
                    pret *= 1.15
                if LU[li, 1] < pret:
                    u = LU[li, 2]
                    qual = 0.12 + (0.30 if pr.sup == SURAT_RAYON else 0.0)
                    probs = [0.45, 0.14, 0.12, qual, 0.04, 0.06, 0.07 + (0.10 if late else 0.0)]
                    s = sum(probs)
                    acc, ri = 0.0, 0
                    for ri, pp in enumerate(probs):
                        acc += pp / s
                        if u < acc:
                            break
                    lag = 1 + int(LU[li, 3] * 9)
                    req_t = final_t + lag
                    req_sec = 9 * 3600 + int((LU[li, 3] * 997 % 1) * 9 * 3600)
                    rcv_t = req_t + 4 + int((LU[li, 2] * 131 % 1) * 4)
                    rejected = (LU[li, 2] * 17 % 1) < 0.04
                    if req_t <= T - 1:
                        return_specs.append(dict(o=o, li=li, req_t=req_t, req_sec=req_sec, rcv_t=rcv_t,
                                                 reason=RETURN_REASONS[ri], rejected=rejected, final_t=final_t,
                                                 rcv_sec=11 * 3600 + int((LU[li, 3] * 313 % 1) * 6 * 3600)))
                        restockable = (not rejected) and RETURN_REASONS[ri] not in ("quality_defect", "damaged_in_transit")
                        if restockable and rcv_t <= T - 1:
                            restock[rcv_t].append((p, LQ[li]))

    def sup_p_late(sup, t):
        return SUP[sup][8][month_idx(days[t])]

    # ─── day loop ───
    for t in range(T):
        d = days[t]
        touched = set()
        for o in cancel_sched.pop(t, []):
            if o.status in ("placed", "backordered"):
                o.status = "cancelled"
                o.cancel_day = t
                for li in range(o.l0, o.l1):
                    p, q = LP[li], LQ[li]
                    if LS[li] == L_RES:
                        reserved[p] -= q
                        touched.add(p)
                    elif LS[li] == L_BACK:
                        backlog_units[p] -= q
                    if LS[li] in (L_RES, L_BACK):
                        LS[li] = L_CANC
        for po in arrivals.pop(t, []):
            p = po["p"]
            on_hand[p] += po["qty"]
            inbound[p] -= po["qty"]
            touched.add(p)
        for (p, q) in restock.pop(t, []):
            on_hand[p] += q
            ret_mv[(p, t)] += q
            touched.add(p)
        for p in range(N):
            a = ADJ_U[t, p]
            if a[0] < 0.0022:
                dlt = 1 + int(a[1] * 3)
                if a[1] > 0.5 or on_hand[p] - reserved[p] < dlt:
                    dlt = 1 + int(a[1] * 2) if a[1] > 0.5 else 0
                    if dlt:
                        on_hand[p] += dlt
                        adj_mv.append((t, p, dlt, "adjustment"))
                        touched.add(p)
                else:
                    on_hand[p] -= dlt
                    adj_mv.append((t, p, -dlt, "adjustment"))
            if a[2] < 0.0012:
                q = 1 + int(a[3] * 3)
                if on_hand[p] - reserved[p] >= q:
                    on_hand[p] -= q
                    adj_mv.append((t, p, -q, "write_off"))
        for p in sorted(touched):
            fill_backlog(p, t)
        # new orders
        for g in GO["day_orders"][t]:
            l0, l1 = GO["O_l0"][g], GO["O_l1"][g]
            unres, any_back, live = 0, False, 0
            for li in range(l0, l1):
                p, q = LP[li], LQ[li]
                dq = backlog[p]
                while dq and LS[dq[0]] != L_BACK:
                    dq.popleft()
                if not dq and on_hand[p] - reserved[p] >= q:
                    reserved[p] += q
                    LS[li] = L_RES
                    live += 1
                elif LU[li, 0] < LOST_P:
                    LS[li] = L_LOST
                    lost_units[p, t] += q
                else:
                    LS[li] = L_BACK
                    backlog[p].append(li)
                    backlog_units[p] += q
                    unres += 1
                    any_back = True
                    live += 1
            if live == 0:
                continue
            oid += 1
            o = Order()
            o.g, o.oid, o.day, o.sec = g, oid, t, GO["O_sec"][g]
            o.no = f"ST-{days[t].strftime('%y%m%d')}-{oid:05d}"
            o.cust, o.chan, o.l0, o.l1 = GO["O_cust"][g], GO["O_chan"][g], l0, l1
            o.unres, o.had_back, o.ship, o.disp_t, o.ready_t, o.elig_t, o.cancel_day = unres, any_back, None, None, None, None, None
            o.wholesale = GO["O_wh"][g]
            o.status = "backordered" if unres else "placed"
            ct = None
            if OU[g, 0] < 0.022:
                ct = t + 1 + int(OU[g, 1] * 3)
            if any_back and OU[g, 2] < 0.30:
                w = t + 5 + int(OU[g, 3] * 20)
                ct = w if ct is None else min(ct, w)
            o.cancel_t = ct
            if ct is not None and ct < T:
                cancel_sched[ct].append(o)
            orders.append(o)
            obyg[g] = o
            # promotion = promo of the line with largest discount
            best, bp = 0.0, -1
            for li in range(l0, l1):
                if LS[li] != L_LOST:
                    pc = promo_pct[LP[li], t]
                    if pc > best:
                        best, bp = pc, int(promo_idx[LP[li], t])
            o.promo = bp
            if unres == 0:
                set_ready(o, t)
        # dispatch
        for o in sorted(dock_sched.pop(t, []), key=lambda x: x.oid):
            dock.append(o)
        cap = 90 if d.weekday() == 6 else 190
        k = 0
        while dock and k < cap:
            o = dock.popleft()
            if o.status != "placed":
                continue
            dispatch(o, t, k)
            k += 1
        dock_len[t] = sum(1 for o in dock if o.status == "placed")
        # reorder
        for p in range(N):
            pr = prods[p]
            if pr.life == "clearance":
                continue
            lead = lead_now(pr.sup, t)
            rp_eff = int(math.ceil(pr.rate_u * (lead + pr.safety)))
            pos = on_hand[p] - reserved[p] + inbound[p] - backlog_units[p]
            if pos < rp_eff:
                kk = po_count[p]
                po_count[p] += 1
                u = PO_U[p, kk % KMAX]
                sup = pr.sup
                if pr.dual and t >= dual_from and (p + kk) % 2 == 0:
                    sup = NARMADA
                promised_lead = lead_now(sup, t) if sup != NARMADA else 12
                pl = sup_p_late(sup, t)
                if sup == KAVERI:
                    kav_acc += pl + (u[0] - 0.5) * 0.45
                    late = kav_acc >= 1.0
                    if late:
                        kav_acc -= 1.0
                else:
                    late = bool(u[0] < pl)
                if sup == NARMADA and pr.sup == KAVERI:
                    late = bool(u[0] < 0.08)
                mean_d = SUP[sup][9] if sup != KAVERI else (7.0 if t < 80 else 8.5)
                if late:
                    delay = 1 + min(int(-math.log(max(1e-9, 1 - u[1])) * (mean_d - 1)), int(2.3 * mean_d))
                else:
                    delay = -int(u[2] * 3)
                lead_act = max(3, promised_lead + delay)
                qty = pr.rq + max(0, backlog_units[p])
                cancelled = bool(u[3] < 0.012)
                ucost = round(pr.cost * (1.04 if (sup == NARMADA and pr.sup == KAVERI) else 1.0) * (1 + (u[4] - 0.5) * 0.04), 2)
                po = dict(id=len(pos_list) + 1, p=p, sup=sup, qty=qty, cost=ucost, ord_t=t,
                          promised=d + dt.timedelta(days=promised_lead), recv_t=t + lead_act,
                          cancelled=cancelled, late=late, delay=delay, lead=lead_act)
                pos_list.append(po)
                if not cancelled:
                    inbound[p] += qty
                    if t + lead_act < T:
                        arrivals[t + lead_act].append(po)
        for p in range(N):
            back_units_day[p, t] = backlog_units[p]
            snaps.append((t, p, on_hand[p], reserved[p], on_hand[p] - reserved[p], inbound[p]))
    return dict(orders=orders, obyg=obyg, LS=LS, sale_mv=sale_mv, ret_mv=ret_mv, adj_mv=adj_mv, pos=pos_list,
                snaps=snaps, lost_units=lost_units, back_units_day=back_units_day, dock_len=dock_len,
                return_specs=return_specs, final=dict(on_hand=on_hand, reserved=reserved, inbound=inbound,
                                                      backlog_units=backlog_units))


# ───────────────────────── dev helpers ─────────────────────────
def quick_stats(W, GO, S):
    prods, T, N = W["prods"], W["T"], W["N"]
    orders = S["orders"]
    hero = next(p for p in prods if p.hero)
    hp = hero.id - 1
    LP, LQ = GO["LP"], GO["LQ"]
    nlines = sum(1 for o in orders for li in range(o.l0, o.l1) if S["LS"][li] != L_LOST)
    st = defaultdict(int)
    for o in orders:
        st[o.status] += 1
    print("orders", len(orders), "lines", nlines, "POs", len(S["pos"]), "returns", len(S["return_specs"]))
    print("status", dict(st))
    snap = {(t, p): (oh, rs, av, ib) for t, p, oh, rs, av, ib in S["snaps"]}
    hs = snap[(T - 1, hp)]
    d28 = 0
    for o in orders:
        if o.day >= T - 28:
            for li in range(o.l0, o.l1):
                if LP[li] == hp and S["LS"][li] != L_LOST:
                    d28 += LQ[li]
    openpo = [po for po in S["pos"] if po["p"] == hp and po["recv_t"] > T - 1 and not po["cancelled"]]
    print("HERO final on_hand/res/avail/inb", hs, "28d/day", round(d28 / 28, 1),
          "open PO promised", [str(po["promised"]) for po in openpo], "ordered", [W["days"][po["ord_t"]].isoformat() for po in openpo])
    return hs, d28 / 28, openpo


def hero_ok(W, GO, S):
    prods, T = W["prods"], W["T"]
    hp = next(p.id for p in prods if p.hero) - 1
    snap = {(t, p): (oh, rs, av, ib) for t, p, oh, rs, av, ib in S["snaps"] if p == hp}
    av = snap[(T - 1, hp)][2]
    d28 = 0
    for o in S["orders"]:
        if o.day >= T - 28:
            for li in range(o.l0, o.l1):
                if GO["LP"][li] == hp and S["LS"][li] != L_LOST:
                    d28 += GO["LQ"][li]
    openpo = [po for po in S["pos"] if po["p"] == hp and po["recv_t"] > T - 1 and not po["cancelled"]]
    if len(openpo) != 1:
        return False
    po = openpo[0]
    gap = (po["promised"] - W["as_of"]).days
    return 72 <= av <= 98 and 9.3 <= d28 / 28 <= 13.7 and 5 <= gap <= 9


def build_sim(seed, start, as_of, hero_init):
    W = build_world(seed, start, as_of, hero_init)
    lam, counts, promo_pct, promo_idx = demand_matrix(W)
    GO = gen_orders(W, counts, promo_pct, promo_idx)
    S = simulate(W, GO, promo_pct, promo_idx)
    return W, GO, S, promo_pct, promo_idx, lam, counts


# ───────────────────────── assembly of relational rows ─────────────────────────
def inr(x: float) -> str:
    x = float(x)
    if abs(x) >= 1e7:
        return f"₹{x / 1e7:.2f} crore"
    if abs(x) >= 1e5:
        return f"₹{x / 1e5:.1f} lakh"
    return f"₹{x:,.0f}"


def pct(x: float, nd: int = 0) -> str:
    return f"{x:.{nd}f}%"


def assemble(W, GO, S, promo_pct, promo_idx):
    prods, T, N, days, start = W["prods"], W["T"], W["N"], W["days"], W["start"]
    cust = W["cust"]
    LP, LQ, LS, OU, LU = GO["LP"], GO["LQ"], S["LS"], GO["OU"], GO["LU"]
    cutoff = day_ts(start, T - 1, 86399)
    R: dict = {"T": T, "N": N, "days": days, "cutoff": cutoff}
    carrier_cum = np.cumsum([c[1] for c in CARRIERS])

    units = np.zeros((N, T))
    rev = np.zeros((N, T))
    gp = np.zeros((N, T))
    disc = np.zeros((N, T))
    day_rev = np.zeros(T)
    day_ord = np.zeros(T, dtype=int)
    items, order_rows, oinfo = [], [], {}
    item_of_line = {}
    iid = 0
    for o in S["orders"]:
        gross = dsc = 0.0
        lines = []
        for li in range(o.l0, o.l1):
            if LS[li] == L_LOST:
                continue
            p, q = LP[li], LQ[li]
            pr = prods[p]
            pc = float(promo_pct[p, o.day])
            dd = round(q * pr.price * pc / 100.0, 2)
            lt = round(q * pr.price - dd, 2)
            iid += 1
            items.append((iid, o.oid, p + 1, q, pr.price, pr.cost, dd, lt))
            item_of_line[li] = iid
            lines.append((li, iid, p, q, lt))
            gross += q * pr.price
            dsc += dd
            if o.status != "cancelled":
                units[p, o.day] += q
                rev[p, o.day] += lt
                gp[p, o.day] += lt - q * pr.cost
                disc[p, o.day] += dd
        oinfo[o.oid] = dict(o=o, lines=lines, gross=round(gross, 2), disc=round(dsc, 2), net=round(gross - dsc, 2))
        if o.status != "cancelled":
            day_rev[o.day] += gross - dsc
            day_ord[o.day] += 1
    R.update(units=units, rev=rev, gp=gp, disc=disc, day_rev=day_rev, day_ord=day_ord, items=items, oinfo=oinfo,
             item_of_line=item_of_line)

    # shipments and events
    ships, events = [], []
    sid = eid = 0
    ship_info = []
    for o in S["orders"]:
        if o.status == "cancelled" or o.status == "backordered":
            continue
        ci_ = oinfo[o.oid]
        c = cust[o.cust]
        if o.ship is None:   # placed, awaiting dispatch -> pending shipment
            ci = min(int(np.searchsorted(carrier_cum, OU[o.g, 7] * carrier_cum[-1], side="right")), len(CARRIERS) - 1)
            promised = days[o.day] + dt.timedelta(days=2 + SLA[c[8]] + (2 if o.had_back else 0))
            sid += 1
            ships.append((sid, o.oid, CARRIERS[ci][0], None, promised, None, "pending"))
            ready_sec = (o.sec + 180) if o.ready_t == o.day else 8 * 3600 + int(OU[o.g, 13] * 3600)
            ets = day_ts(start, o.ready_t, ready_sec)
            eid += 1
            events.append((eid, sid, ets, "created", "Bhiwandi Fulfilment Centre, Maharashtra", "Order reserved; awaiting dispatch"))
            ship_info.append(dict(o=o, sid=sid, status="pending", sh=None, deliv_t=None, late_days=0, promised=promised, carrier=CARRIERS[ci][0]))
            continue
        sh = o.ship
        sid += 1
        att, final_t = sh["att"], sh["final_t"]
        if final_t is not None and final_t <= T - 1:
            status, deliv = "delivered", day_ts(start, final_t, sh["deliv_sec"])
        elif sh["terminal"] and att <= T - 1:
            status, deliv = ("returned_to_origin" if (T - 1 - att) >= 5 else "failed"), None
        else:
            status, deliv = "in_transit", None
        shipped_at = day_ts(start, sh["disp_t"], sh["ship_sec"])
        ships.append((sid, o.oid, sh["carrier"], shipped_at, sh["promised"], deliv, status))
        late_days = 0
        if status == "delivered":
            late_days = max(0, (days[final_t] - sh["promised"]).days)
        ship_info.append(dict(o=o, sid=sid, status=status, sh=sh, deliv_t=final_t if status == "delivered" else None,
                              late_days=late_days, promised=sh["promised"], carrier=sh["carrier"]))
        ready_sec = (o.sec + 180) if o.ready_t == o.day else 8 * 3600 + int(OU[o.g, 13] * 3600)

        def ev(ts, typ, loc, note):
            nonlocal eid
            if ts <= cutoff:
                eid += 1
                events.append((eid, sid, ts, typ, loc, note))
        ev(day_ts(start, o.ready_t, ready_sec), "created", "Bhiwandi Fulfilment Centre, Maharashtra", "Order reserved; awaiting dispatch")
        ev(day_ts(start, sh["disp_t"], sh["pick_sec"]), "picked", "Bhiwandi Fulfilment Centre, Maharashtra", "Packed and labelled")
        ev(shipped_at, "in_transit", "Bhiwandi Fulfilment Centre, Maharashtra", f"Handed over to {sh['carrier']}")
        city = c[3]
        tdays = att - sh["disp_t"]
        if tdays >= 3:
            ev(day_ts(start, sh["disp_t"] + 2, 13 * 3600 + int(OU[o.g, 13] * 7200)), "in_transit", f"{city} regional sort centre", "Arrived at destination hub")
        if sh["delay"] > 0 and att - 1 > sh["disp_t"]:
            mon = (start + dt.timedelta(days=att - 1)).month in (7, 8, 9)
            why = ["Heavy rain on the transit lane", "Hub congestion at the destination sort centre"][0 if mon and OU[o.g, 13] < 0.5 else 1]
            if days[o.day] >= D(2026, 10, 5):
                why = "Festive-season volume surge at the carrier hub"
            ev(day_ts(start, att - 1, 16 * 3600), "delayed", f"{city} regional sort centre", why)
        ev(day_ts(start, att, 8 * 3600 + 1800), "out_for_delivery", f"{city} delivery station", "Out for delivery")
        if sh["failed1"]:
            reasons = ["Customer not available", "Address could not be located", "Premises closed", "COD amount not ready"]
            ev(day_ts(start, att, 14 * 3600 + int(OU[o.g, 12] * 14400)), "failed", city, reasons[int(OU[o.g, 13] * 4) % 4])
            if not sh["terminal"]:
                ev(day_ts(start, final_t, 8 * 3600 + 2400), "out_for_delivery", f"{city} delivery station", "Re-attempt scheduled")
                ev(day_ts(start, final_t, sh["deliv_sec"]), "delivered", city, "Delivered on re-attempt")
            else:
                ev(day_ts(start, att + 2, 11 * 3600), "failed", city, "Second attempt failed; shipment held")
                ev(day_ts(start, att + 5, 10 * 3600), "returned_to_origin", f"{city} delivery station", "Returning to origin")
        else:
            ev(day_ts(start, att, sh["deliv_sec"]), "delivered", city, "Delivered to customer")
    R.update(ships=ships, events=events, ship_info=ship_info)

    # returns
    specs = sorted(S["return_specs"], key=lambda r: (r["req_t"], r["req_sec"], r["o"].oid, r["li"]))
    returns, ret_by_order = [], defaultdict(list)
    for i, r in enumerate(specs, 1):
        o, li = r["o"], r["li"]
        iid_ = item_of_line[li]
        lt = next(l[4] for l in oinfo[o.oid]["lines"] if l[0] == li)
        req_ts = day_ts(start, r["req_t"], r["req_sec"])
        rcv_ts = day_ts(start, r["rcv_t"], r["rcv_sec"])
        rl = 1 + int((LU[li, 3] * 57 % 1) * 4)
        ref_ts = day_ts(start, r["rcv_t"] + rl, 12 * 3600 + int((LU[li, 2] * 91 % 1) * 18000))
        if r["rejected"]:
            status, amt, rts = "rejected", 0.0, None
        elif ref_ts <= cutoff:
            status, amt, rts = "refunded", lt, ref_ts
        elif rcv_ts <= cutoff:
            status, amt, rts = "received", lt, None
        else:
            status, amt, rts = "requested", 0.0, None
        returns.append((i, o.oid, iid_, LP[li] + 1, req_ts, r["reason"], status, amt, rts))
        if status != "rejected":
            ret_by_order[o.oid].append(li)
        r["rid"], r["status"], r["amt"] = i, status, amt
    R.update(returns=returns, specs=specs)

    # final order status
    rows = []
    for o in S["orders"]:
        inf = oinfo[o.oid]
        if o.status == "cancelled":
            st = "cancelled"
        elif o.status == "backordered":
            st = "backordered"
        elif o.status == "placed":
            st = "placed"
        else:
            sh = o.ship
            if sh["final_t"] is not None and sh["final_t"] <= T - 1:
                st = "delivered"
                rl = ret_by_order.get(o.oid, [])
                if rl:
                    live = [l[0] for l in inf["lines"]]
                    st = "returned" if all(l in rl for l in live) else "partially_returned"
            elif sh["terminal"] and sh["att"] <= T - 1:
                st = "failed_delivery"
            else:
                st = "shipped"
        o.status = st
        c = cust[o.cust]
        promo_id = (o.promo + 1) if o.promo >= 0 else None
        rows.append((o.oid, o.no, o.cust + 1, day_ts(start, o.day, o.sec), o.chan, st, promo_id, inf["gross"], inf["disc"], inf["net"], c[3], c[4]))
    R["orders"] = rows

    # purchase orders
    po_rows = []
    pdelay = {}
    for po in S["pos"]:
        pr = prods[po["p"]]
        recv = None
        if po["cancelled"]:
            status = "cancelled"
        elif po["recv_t"] <= T - 1:
            status, recv = "received", days[po["recv_t"]]
        else:
            status = "in_transit" if (T - 1 - po["ord_t"]) >= 4 else "open"
        sup = SUP[po["sup"]]
        notes = None
        if po["cancelled"]:
            notes = "Cancelled: supplier could not confirm yarn allocation; re-ordered next planning run."
        elif recv is not None:
            dd = (recv - po["promised"]).days
            pdelay[po["id"]] = dd
            if dd >= 7:
                why = {KAVERI: "Dye-house capacity constraint at Erode", 5: "Loom downtime during monsoon floods", 6: "Brocade karigar shortage ahead of festive season"}.get(po["sup"], "Supplier reported fabric shortage")
                notes = f"Received {dd} days after promised date. {why}."
            elif dd > 0:
                notes = f"Received {dd} days late."
            elif dd < 0:
                notes = f"Received {-dd} days early."
            if po["sup"] == NARMADA and pr.sup == KAVERI:
                notes = (notes + " " if notes else "") + "Dual-source order (Narmada Textiles trial linen line)."
        else:
            od = days[T - 1]
            if po["promised"] < od:
                notes = f"Past promised date ({(od - po['promised']).days} days); supplier chased on call."
                pdelay[po["id"]] = (od - po["promised"]).days
            else:
                notes = "Supplier confirmed production slot." if status == "open" else "Dispatched by supplier; in transit."
            if po["sup"] == NARMADA and pr.sup == KAVERI:
                notes += " Dual-source order (Narmada Textiles trial linen line)."
        po_rows.append((po["id"], f"PO-{po['id']:04d}", po["sup"], po["p"] + 1, po["qty"], po["cost"], days[po["ord_t"]], po["promised"], recv, status, notes))
        po["status"], po["recv_date"] = status, recv
    R.update(pos=po_rows, pdelay=pdelay)

    # snapshots + movements
    AV = np.zeros((N, T), dtype=int)
    OH = np.zeros((N, T), dtype=int)
    INB = np.zeros((N, T), dtype=int)
    snap_rows = []
    for t, p, oh, rs, av, ib in S["snaps"]:
        AV[p, t], OH[p, t], INB[p, t] = av, oh, ib
        snap_rows.append((days[t], p + 1, oh, rs, av, ib))
    R.update(snaps=snap_rows, AV=AV, OH=OH, INB=INB)
    mv = []
    for (p, t), q in S["sale_mv"].items():
        mv.append((t, 19 * 3600 + p, p, "sale", -q, f"DISPATCH-{days[t]:%Y%m%d}"))
    for po in S["pos"]:
        if not po["cancelled"] and po["recv_t"] <= T - 1:
            mv.append((po["recv_t"], 11 * 3600 + (po["id"] * 37) % 7200, po["p"], "receipt", po["qty"], f"PO-{po['id']:04d}"))
    for (p, t), q in S["ret_mv"].items():
        mv.append((t, 15 * 3600 + 1800 + p, p, "return", q, f"RETURNS-{days[t]:%Y%m%d}"))
    for t, p, q, kind in S["adj_mv"]:
        mv.append((t, 20 * 3600 + (1800 if kind == "write_off" else 0) + p, p, kind, q,
                   (f"CYCLE-COUNT-{days[t]:%Y%m%d}" if kind == "adjustment" else f"DAMAGE-{days[t]:%Y%m%d}")))
    mv.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
    R["movements"] = [(i, m[2] + 1, day_ts(start, m[0], m[1]), m[3], m[4], m[5]) for i, m in enumerate(mv, 1)]

    # reference rows
    R["suppliers"] = [(s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7]) for s in SUPPLIERS]
    prow = []
    for p in prods:
        lead = 10 if p.sup == KAVERI else SUP[p.sup][6]
        rp = 0 if p.life == "clearance" else int(math.ceil(p.rate_u * (lead + p.safety)))
        prow.append((p.id, p.sku, p.name, p.cat, p.fabric, p.sup, p.cost, p.price, p.launched, rp, p.rq, p.life))
        p.rp_s = rp
    R["products"] = prow
    R["customers"] = [(c[0], c[1], c[2], c[3], c[4], c[5], c[6], c[7]) for c in cust]
    return R


# ───────────────────────── support tickets ─────────────────────────
def gen_tickets(W, GO, S, R):
    rng = np.random.default_rng([W["seed"], 4242])
    prods, T, days, start, cust = W["prods"], W["T"], W["days"], W["start"], W["cust"]
    cutoff = R["cutoff"]
    oinfo = R["oinfo"]
    LP = GO["LP"]
    tix = []

    def add(trigger_ts, lag_h, o, category, prio, summary, chans=("email", "chat", "phone", "whatsapp", "instagram")):
        ts = trigger_ts + dt.timedelta(hours=float(lag_h))
        if ts > cutoff:
            return
        tix.append(dict(ts=ts, o=o, cat=category, prio=prio, summary=summary, chan=chans[int(rng.integers(len(chans)))], cust=o.cust))

    def first_item(o):
        l = oinfo[o.oid]["lines"][0]
        return prods[l[2]]

    for si in R["ship_info"]:
        o, sh = si["o"], si["sh"]
        pr = first_item(o)
        if sh is None:
            continue
        pd_ts = day_ts(start, 0, 0) + dt.timedelta(days=(si["promised"] - start).days, hours=20)
        ld = si["late_days"]
        if si["status"] == "delivered" and ld > 0:
            if rng.random() < 0.09 + 0.045 * min(ld, 5):
                prio = "high" if ld >= 4 else "normal"
                txt = rng.choice([
                    f"Order {o.no} ({pr.name}) was promised by {si['promised']:%d %b} and reached the customer {ld} day(s) late; customer wants an explanation and asks for the shipping fee back.",
                    f"Customer chased {si['carrier']} for order {o.no} - delivered {ld} days after the promised date. Wanted to know why the tracking showed no movement.",
                    f"Late delivery complaint on {o.no}: gift needed by {si['promised']:%d %b}, arrived {ld} day(s) later. Requested goodwill credit."])
                add(pd_ts, rng.uniform(2, 30) + 24 * ld, o, "delivery_delay", prio, str(txt))
        elif si["status"] == "in_transit" and si["promised"] < W["as_of"]:
            if rng.random() < 0.30:
                add(pd_ts, rng.uniform(1, 30), o, "delivery_delay", "high",
                    f"Order {o.no} ({pr.name}) is past its promised date of {si['promised']:%d %b} and still shows in transit with {si['carrier']}; customer asks for a firm delivery date.")
        if sh["failed1"] and sh["att"] <= T - 1:
            p_ = 0.88 if sh["terminal"] else 0.5
            if rng.random() < p_:
                prio = "urgent" if sh["terminal"] else "high"
                txt = (f"Delivery of {o.no} failed twice with {sh['carrier']} and the parcel is being returned; customer wants a re-dispatch or refund."
                       if sh["terminal"] else
                       rng.choice([f"{sh['carrier']} marked order {o.no} as undeliverable although the customer was home; asked for re-attempt.",
                                   f"First delivery attempt on {o.no} failed ({sh['carrier']}); customer requests a call before the re-attempt.",
                                   f"Failed-delivery report for {o.no}: address landmark not found by the delivery partner."]))
                add(day_ts(start, sh["att"], 17 * 3600), rng.uniform(1, 20), o, "failed_delivery", prio, str(txt))
    # backorders
    for inf in R["oinfo"].values():
        o = inf["o"]
        if not o.had_back:
            continue
        end = o.ready_t if o.ready_t is not None else (o.cancel_day if o.cancel_day is not None else T - 1)
        wait = end - o.day
        if wait >= 4 and rng.random() < 0.18 + 0.02 * min(wait, 14):
            pr = first_item(o)
            cancelled = o.status == "cancelled"
            cat = "order_cancellation" if cancelled and rng.random() < 0.6 else "backorder_delay"
            prio = "high" if wait >= 10 else "normal"
            if cat == "backorder_delay":
                txt = f"Order {o.no} has been on backorder for {wait} days (waiting on {pr.name}); customer asks whether to keep waiting and wants a revised delivery date."
            else:
                txt = f"Customer cancelled {o.no} after waiting {wait} days for {pr.name} to come back in stock; asks for prepaid amount to be refunded."
            add(day_ts(start, o.day + min(wait, 6), 11 * 3600), rng.uniform(0, 36), o, cat, prio, txt)
    # returns
    for r in R["specs"]:
        o = r["o"]
        pr = prods[LP[r["li"]]]
        req_ts = day_ts(start, r["req_t"], r["req_sec"])
        reason = r["reason"]
        if reason == "quality_defect" and rng.random() < 0.5:
            add(req_ts, rng.uniform(0, 12), o, "product_quality", "high",
                f"Quality complaint on {pr.name} ({pr.sku}) from order {o.no}: customer reports {rng.choice(['stitching coming apart', 'colour bleeding in first wash', 'fabric thinner than shown', 'uneven dyeing'])}. Return {r['rid']} raised.")
        elif reason == "wrong_item" and rng.random() < 0.55:
            add(req_ts, rng.uniform(0, 12), o, "wrong_item", "high", f"Customer received a different item from the one ordered in {o.no} (expected {pr.name}). Return {r['rid']} raised.")
        elif reason == "damaged_in_transit" and rng.random() < 0.6:
            add(req_ts, rng.uniform(0, 12), o, "damaged_item", "high", f"{pr.name} arrived damaged in order {o.no}; photos attached. Return {r['rid']} raised.")
        elif reason == "late_delivery" and rng.random() < 0.3:
            add(req_ts, rng.uniform(0, 12), o, "delivery_delay", "normal", f"Customer is returning {pr.name} from {o.no} because it arrived too late for the occasion.")
        elif reason == "size_fit" and rng.random() < 0.07:
            add(req_ts, rng.uniform(0, 24), o, "size_exchange", "low", f"Wants an exchange to a different size for {pr.name} (order {o.no}); asks whether the size chart is accurate.")
        elif r["status"] == "received" and r["rcv_t"] + 5 < T and rng.random() < 0.3:
            add(day_ts(start, r["rcv_t"] + 5, 10 * 3600), rng.uniform(0, 24), o, "refund_status", "normal", f"Refund for return {r['rid']} (order {o.no}) still not credited {5} days after the parcel was received.")
    # baseline noise
    base_cats = [("order_status", 0.34, "normal", "Asked for an update on order {no}; tracking link not opening."),
                 ("payment_issue", 0.14, "normal", "Payment deducted but order {no} shows pending; asks for confirmation."),
                 ("address_change", 0.12, "low", "Requests address change on order {no} before dispatch."),
                 ("product_query", 0.22, "low", "Pre-purchase question about fabric care and sizing for an item in order {no}."),
                 ("coupon_issue", 0.10, "low", "Coupon not applied on order {no}; asks for the discount to be honoured."),
                 ("invoice_request", 0.08, "low", "Needs a GST invoice for order {no}.")]
    bp = np.array([b[1] for b in base_cats])
    for inf in R["oinfo"].values():
        o = inf["o"]
        if rng.random() < 0.068:
            b = base_cats[int(rng.choice(len(base_cats), p=bp))]
            ts = day_ts(start, o.day, o.sec) + dt.timedelta(hours=float(rng.uniform(1, 70)))
            if ts <= cutoff:
                tix.append(dict(ts=ts, o=o, cat=b[0], prio=b[2], summary=b[3].format(no=o.no), chan=("email", "chat", "phone", "whatsapp", "instagram")[int(rng.integers(5))], cust=o.cust))
    tix.sort(key=lambda x: (x["ts"], x["o"].oid, x["cat"]))
    rows = []
    for i, tk in enumerate(tix, 1):
        age_h = (cutoff - tk["ts"]).total_seconds() / 3600
        res_h = float(rng.uniform(2, 60)) * (1.8 if tk["prio"] in ("urgent", "high") else 1.0)
        status, rts = "resolved", tk["ts"] + dt.timedelta(hours=res_h)
        if tk["prio"] == "urgent" and rng.random() < 0.55:
            status = "escalated"
            rts = None
        elif tk["prio"] == "high" and rng.random() < 0.10:
            status, rts = "escalated", None
        if status == "resolved" and (rts > cutoff or age_h < 36 and rng.random() < 0.6):
            status, rts = "open", None
        if status == "escalated" and age_h > 24 * 12 and rng.random() < 0.7:
            status, rts = "resolved", tk["ts"] + dt.timedelta(hours=float(rng.uniform(30, 140)))
            if rts > cutoff:
                status, rts = "escalated", None
        tk["status"], tk["resolved"], tk["id"] = status, rts, i
        rows.append((i, tk["cust"] + 1, tk["o"].oid, tk["ts"], tk["chan"], tk["cat"], tk["prio"], status, rts, tk["summary"]))
    R["tickets"] = rows
    R["tix"] = tix
    return rows

# ───────────────────────── analytics used by the narrative ─────────────────────────
class Ana:
    pass


def analyze(W, GO, S, R):
    A = Ana()
    prods, T, N, days, start, as_of = W["prods"], W["T"], W["N"], W["days"], W["start"], W["as_of"]
    A.W, A.R, A.S, A.GO = W, R, S, GO
    A.pbs = {p.sku: p for p in prods}
    A.hero = A.pbs[HERO_SKU]
    A.hp = A.hero.id - 1
    A.di = lambda d: (d - start).days
    A.ds = lambda t: f"{days[max(0, min(t, T - 1))].day} {days[max(0, min(t, T - 1))]:%b}"
    AV = R["AV"]
    eps = []
    for p in range(N):
        if prods[p].life == "clearance":
            continue
        t = 0
        while t < T:
            if AV[p, t] <= 1:
                e = t
                while e + 1 < T and (AV[p, e + 1] <= 1 or (e + 4 < T and AV[p, e + 2] <= 1) or (e + 4 < T and AV[p, e + 3] <= 1)):
                    e += 1
                while AV[p, e] > 1:
                    e -= 1
                eps.append(dict(p=p, ts=t, te=e, n=e - t + 1))
                t = e + 1
            else:
                t += 1
    A.eps = eps
    # supplier punctuality by promised month
    posr = R["pos"]
    A.sup_m = defaultdict(lambda: defaultdict(lambda: [0, 0, 0.0]))
    for (pid, no, sup, prod, qty, cost, od, prm, rcv, st, notes) in posr:
        if st == "cancelled":
            continue
        if rcv is not None:
            late, dd = rcv > prm, (rcv - prm).days
        elif prm < as_of:
            late, dd = True, (as_of - prm).days
        else:
            continue
        m = A.sup_m[sup][(prm.year, prm.month)]
        m[1] += 1
        m[0] += 0 if late else 1
        m[2] += max(0, dd)
    # shipments
    A.ship_by_month = defaultdict(lambda: [0, 0, 0])
    for si in R["ship_info"]:
        if si["status"] == "delivered":
            d = days[si["deliv_t"]]
            m = A.ship_by_month[(d.year, d.month)]
            m[0] += 1
            m[1] += 1 if si["late_days"] > 0 else 0
    # promotions
    A.pstats = {}
    units, rev, gp, disc = R["units"], R["rev"], R["gp"], R["disc"]
    lost = S["lost_units"]
    for k, (name, s, e, pc, scope, fabs, up, owner) in enumerate(PROMOS):
        pids = [p.id - 1 for p in prods if (scope is None or p.cat == scope) and (fabs is None or p.fabric in fabs)]
        t0, t1 = max(0, A.di(s)), min(T - 1, A.di(e))
        if t0 > T - 1:
            continue
        a0 = max(0, t0 - 14)
        n_pre = max(1, t0 - a0)
        idx = np.array(pids)
        u_pre = units[idx, a0:t0].sum() / n_pre if t0 > a0 else units[idx, t1 + 1:t1 + 6].sum() / 5
        g_pre = gp[idx, a0:t0].sum() / n_pre if t0 > a0 else gp[idx, t1 + 1:t1 + 6].sum() / 5
        r_pre = rev[idx, a0:t0].sum() / n_pre if t0 > a0 else rev[idx, t1 + 1:t1 + 6].sum() / 5
        nd = t1 - t0 + 1
        u_pr = units[idx, t0:t1 + 1].sum() / nd
        r_pr = rev[idx, t0:t1 + 1].sum()
        g_pr = gp[idx, t0:t1 + 1].sum() / nd
        so = sorted({ep["p"] for ep in eps if ep["p"] in pids and ep["ts"] <= t1 and ep["te"] >= t0})
        st = dict(pids=pids, t0=t0, t1=t1, nd=nd, u_pre=u_pre, u_pr=u_pr, rev=r_pr, gp_day=g_pr, gp_pre=g_pre,
                  uplift=(u_pr / u_pre - 1) * 100 if u_pre > 0 else 0.0,
                  margin=(gp[idx, t0:t1 + 1].sum() / r_pr * 100) if r_pr else 0.0,
                  margin_pre=(g_pre / r_pre * 100) if r_pre else 0.0,
                  lost=int(lost[idx, t0:t1 + 1].sum()), disc=float(disc[idx, t0:t1 + 1].sum()),
                  units=float(units[idx, t0:t1 + 1].sum()), so=so)
        if st["uplift"] >= 40 and st["gp_day"] >= 1.05 * st["gp_pre"]:
            st["verdict"] = "positive"
        elif st["uplift"] < 20 or st["gp_day"] < 0.9 * st["gp_pre"]:
            st["verdict"] = "negative"
        else:
            st["verdict"] = "mixed"
        if name == LINEN_FEST:
            st["verdict"] = "mixed"
        A.pstats[k] = st
    return A


def week_metrics(A, t0, t1):
    """Business metrics over day indexes [t0, t1]."""
    R, W = A.R, A.W
    t0, t1 = max(0, t0), min(W["T"] - 1, t1)
    orders = int(R["day_ord"][t0:t1 + 1].sum())
    revenue = float(R["day_rev"][t0:t1 + 1].sum())
    n = late = 0
    for si in R["ship_info"]:
        if si["status"] == "delivered" and t0 <= si["deliv_t"] <= t1:
            n += 1
            late += 1 if si["late_days"] > 0 else 0
    so = [ep for ep in A.eps if ep["ts"] <= t1 <= ep["te"]]
    so.sort(key=lambda e: -W["prods"][e["p"]].rate)
    back = int(A.S["back_units_day"][:, t1].sum())
    late_pos = 0
    names = []
    for (pid, no, sup, prod, qty, cost, od, prm, rcv, st, notes) in R["pos"]:
        if st == "cancelled" or W["days"][t1] < od:
            continue
        if prm < W["days"][t1] and (rcv is None or rcv > W["days"][t1]):
            late_pos += 1
            if len(names) < 2:
                names.append(f"PO-{pid:04d}")
    return dict(orders=orders, revenue=revenue, deliveries=n, late=late, late_rate=(late / n * 100 if n else 0.0),
                stockouts=len(so), so_names=[W["prods"][e["p"]].name for e in so[:2]], back_units=back,
                late_pos=late_pos, po_names=names, dock=A.S["dock_len"][t1])


# ───────────────────────── narrative book ─────────────────────────
def ent(typ, id_, name):
    return {"type": typ, "id": id_, "name": name}


def evd(table, id_, label):
    return {"table": table, "id": id_, "label": label}


class Book:
    def __init__(self, A, rng):
        self.A, self.rng = A, rng
        self.W = A.W
        self.meet = []      # dict(key, t(datetime), title, dept, att, summary, decs, acts, series)
        self.decs = []
        self.comm = []
        self.mem_extra = []  # events, escalations, objectives (dict)

    def pick(self, lst):
        return lst[int(self.rng.integers(len(lst)))]

    def owner(self, dept):
        return self.pick(EMP_BY_DEPT[dept])

    # meeting helpers
    def special(self, key, d, hh, mm, title, dept, att, summary, acts=None):
        self.meet.append(dict(key=key, t=dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST), title=title, dept=dept,
                              att=sorted(set(att)), summary=summary, decs=[], series=False, auto=None))

    def dec(self, d, dept, owner, title, rationale, alts, ents, expected, actual, status, out_d=None, evidence=None,
            commits=None, mkey=None, key=None, pre_window=False):
        self.decs.append(dict(date=d, dept=dept, owner=owner, title=title, rationale=rationale, alts=alts, ents=ents,
                              expected=expected, actual=actual, status=status, out_d=out_d, evidence=evidence or [],
                              commits=commits or [], mkey=mkey, key=key, pre=pre_window))

    def commit(self, dec, desc, due, owner=None, status=None, resolved=None, supplier=False, ents=None, evidence=None, outcome=None,
               made=None, mkey=None):
        dec["commits"].append(dict(desc=desc, due=due, owner=owner, status=status, resolved=resolved, supplier=supplier,
                                   ents=ents, evidence=evidence or [], outcome=outcome, made=made, mkey=mkey))


MEETING_SERIES = [
    # key, title, dept label, weekday, hour, interval_days, first, attendee ids, depts handled
    ("ops", "Weekly Ops & Supply Review", "Supply Chain", 0, 10, 7, D(2026, 5, 18), [2, 8, 9, 10, 12, 13, 14], ("Supply Chain", "Operations")),
    ("merch", "Merchandising Range & Stock Review", "Merchandising", 2, 14, 14, D(2026, 5, 20), [4, 5, 6, 7, 10, 23], ("Merchandising",)),
    ("mkt", "Marketing Campaign Sync", "Marketing", 3, 11, 14, D(2026, 5, 21), [15, 16, 17, 18, 4, 7], ("Marketing",)),
    ("cx", "Customer Experience Monthly Review", "Customer Experience", 1, 15, 28, D(2026, 5, 26), [19, 20, 21, 13, 11], ("Customer Experience",)),
    ("fin", "Finance & Margin Review", "Finance", 3, 16, 28, D(2026, 5, 28), [3, 22, 23, 24, 4], ("Finance",)),
    ("exec", "Leadership Monthly Business Review", "Leadership", 4, 17, 28, D(2026, 5, 29), [1, 2, 3, 4, 8, 15, 19, 25], ("Leadership",)),
]


def build_series(bk: Book):
    W = bk.W
    for key, title, dept, wd, hh, step, first, att, depts in MEETING_SERIES:
        d = first
        while d <= W["as_of"]:
            bk.meet.append(dict(key=None, t=dt.datetime(d.year, d.month, d.day, hh, 0, tzinfo=IST), title=title, dept=dept,
                                att=att, summary="", decs=[], series=key, depts=depts, date=d))
            d += dt.timedelta(days=step)


def series_summary(bk: Book, m):
    """Data-driven minutes for a standing meeting."""
    A, rng, W = bk.A, bk.rng, bk.W
    d = m["date"]
    t = A.di(d)
    cur = week_metrics(A, t - 7, t - 1)
    prev = week_metrics(A, t - 14, t - 8)
    chg = (cur["revenue"] / prev["revenue"] - 1) * 100 if prev["revenue"] else 0.0
    key = m["series"]
    opener = bk.pick(["Standing review.", "Regular sync.", "Agenda followed the usual dashboard walk-through.", "Short review of last week's numbers."])
    if key == "ops":
        so = ""
        if cur["stockouts"]:
            so = f" {cur['stockouts']} SKUs at zero availability" + (f" (incl. {', '.join(cur['so_names'])})" if cur["so_names"] else "") + f"; {cur['back_units']} units on backorder."
        else:
            so = " No SKUs at zero availability."
        po = f" {cur['late_pos']} open POs past promised date" + (f" ({', '.join(cur['po_names'])})" if cur["po_names"] else "") + "." if cur["late_pos"] else " No open POs past promised date."
        txt = (f"{opener} Last week: {cur['orders']:,} orders, {inr(cur['revenue'])} net revenue ({chg:+.0f}% WoW). "
               f"Late-delivery rate {cur['late_rate']:.1f}% ({cur['late']} of {cur['deliveries']} deliveries); {cur['dock']} orders waiting at the dock.{so}{po}")
    elif key == "merch":
        t0 = max(0, t - 14)
        U, Rv = W["prods"], A.R["rev"]
        catrev = defaultdict(float)
        for p in W["prods"]:
            catrev[p.cat] += float(Rv[p.id - 1, t0:t].sum())
        top = sorted(catrev.items(), key=lambda x: -x[1])[:2]
        sku_rev = sorted(((float(Rv[p.id - 1, t0:t].sum()), p.name) for p in W["prods"]), reverse=True)[:1]
        slow = sum(1 for p in W["prods"] if A.R["AV"][p.id - 1, max(0, t - 1)] > 150 and A.R["units"][p.id - 1, max(0, t - 28):t].sum() < 6)
        txt = (f"{opener} Fortnight revenue led by {top[0][0]} ({inr(top[0][1])}) and {top[1][0]} ({inr(top[1][1])}); best single SKU was {sku_rev[0][1]}. "
               f"{slow} SKUs hold more than 150 units with fewer than 6 sold in 28 days and were flagged for markdown or delisting review. "
               f"{cur['stockouts']} SKUs at zero availability at the start of the meeting.")
    elif key == "mkt":
        act = [PROMOS[k][0] for k, s in A.pstats.items() if A.di(PROMOS[k][1]) <= t + 14 and A.di(PROMOS[k][2]) >= t - 3]
        txt = (f"{opener} Last fortnight net revenue {inr(cur['revenue'] + prev['revenue'])} across {cur['orders'] + prev['orders']:,} orders. "
               + (f"Promotions live or about to go live: {', '.join(act[:3])}. " if act else "No promotions scheduled in the next two weeks. ")
               + "Paid-social spend and CRM sends were re-phased around the calendar.")
    elif key == "cx":
        t0 = max(0, t - 28)
        tk = [x for x in A.R["tix"] if t0 <= A.di(x["ts"].date()) < t]
        cats = defaultdict(int)
        for x in tk:
            cats[x["cat"]] += 1
        top = sorted(cats.items(), key=lambda x: -x[1])[:3]
        rr = [r for r in A.R["returns"] if t0 <= A.di(r[4].date()) < t]
        rs = defaultdict(int)
        for r in rr:
            rs[r[5]] += 1
        toprs = sorted(rs.items(), key=lambda x: -x[1])[:1]
        txt = (f"{opener} {len(tk):,} tickets in the last 28 days; top categories: " + ", ".join(f"{c.replace('_', ' ')} ({n})" for c, n in top)
               + f". {len(rr)} return requests, led by {toprs[0][0].replace('_', ' ') if toprs else 'n/a'}. Late-delivery rate {cur['late_rate']:.1f}% last week.")
    elif key == "fin":
        t0 = max(0, t - 28)
        rv = float(A.R["rev"][:, t0:t].sum())
        g = float(A.R["gp"][:, t0:t].sum())
        ds = float(A.R["disc"][:, t0:t].sum())
        txt = (f"{opener} Trailing 28 days: net revenue {inr(rv)}, gross margin {g / rv * 100 if rv else 0:.1f}% after discounts, promotional discounts {inr(ds)} "
               f"({ds / (rv + ds) * 100 if rv else 0:.1f}% of gross). Refunds issued in the period: "
               f"{inr(sum(r[7] for r in A.R['returns'] if t0 <= A.di(r[4].date()) < t and r[6] == 'refunded'))}.")
    else:
        rv = float(A.R["day_rev"][max(0, t - 28):t].sum())
        txt = (f"{opener} Trailing 28 days net revenue {inr(rv)}; late-delivery rate {cur['late_rate']:.1f}% last week; "
               f"{cur['stockouts']} SKUs at zero availability; {cur['late_pos']} open POs past promised date. Reviewed department OKR progress and the decision log.")
    return txt


def inr_(x):
    return inr(x)

def ontime(A, sup, d0, d1, prod_sup=None):
    """(on_time, total, avg_delay_of_late) over non-cancelled POs of `sup` promised in [d0, d1]."""
    n = ok = 0
    dl = []
    as_of = A.W["as_of"]
    for (pid, no, s, prod, qty, cost, od, prm, rcv, st, notes) in A.R["pos"]:
        if s != sup or st == "cancelled" or prm < d0 or prm > d1:
            continue
        if prod_sup is not None and A.W["prods"][prod - 1].sup != prod_sup:
            continue
        if rcv is not None:
            late, dd = rcv > prm, (rcv - prm).days
        elif prm < as_of:
            late, dd = True, (as_of - prm).days
        else:
            continue
        n += 1
        ok += 0 if late else 1
        if late:
            dl.append(dd)
    return ok, n, (sum(dl) / len(dl) if dl else 0.0)


def po_label(A, pid):
    row = A.R["pos"][pid - 1]
    dd = A.R["pdelay"].get(pid)
    if row[9] == "received":
        lab = f"PO-{pid:04d} received {abs(dd)} days {'late' if dd > 0 else 'early'}" if dd else f"PO-{pid:04d} received on the promised date"
    else:
        lab = f"PO-{pid:04d} open, promised {row[7]:%d %b}" + (f", {dd} days overdue" if dd and dd > 0 else "")
    return evd("purchase_orders", pid, lab)


def promo_rows(A):
    rows = []
    rng = np.random.default_rng([A.W["seed"], 777])
    for k, (name, s, e, pc, scope, fabs, up, owner) in enumerate(PROMOS):
        st = A.pstats.get(k)
        what = (scope or "sitewide") + (f" ({'/'.join(fabs)})" if fabs else "")
        if name == LINEN_FEST:
            rat = ("Lean into the monsoon and Raksha Bandhan gifting window with a deep discount on linen shirts, where sell-through had softened "
                   "to 9.5 units/day on the hero SKU. Plan assumed 1.8x baseline demand and enough cover from Kaveri Weaves for that level.")
        else:
            rat = rng.choice([
                f"Lift {what} volumes ahead of the next replenishment cycle and give CRM a hook for the {'festive' if s.month >= 8 else 'seasonal'} campaign calendar.",
                f"Clear ageing {what} stock and re-engage lapsed customers; {pc}% was chosen to stay above the contribution-margin floor.",
                f"Respond to competitor pricing in {what}; test price elasticity against the prior fortnight's run-rate."])
            rat = str(rat)
        out = None
        if st:
            v = {"positive": "Judged a success.", "negative": "Judged unsuccessful: the volume uplift did not pay for the margin given away.",
                 "mixed": "Mixed result."}[st["verdict"]]
            out = (f"Units/day {st['u_pr']:.1f} vs {st['u_pre']:.1f} in the prior two weeks ({st['uplift']:+.0f}%); {inr(st['rev'])} net revenue over {st['nd']} days; "
                   f"gross margin {st['margin']:.1f}% vs {st['margin_pre']:.1f}% before; discounts given {inr(st['disc'])}.")
            if st["so"]:
                out += f" {len(st['so'])} in-scope SKUs hit zero availability and {st['lost']} units of demand were lost."
            out += " " + v
        rows.append((k + 1, f"PR-{s:%y%m}-{k + 1:02d}", name, s, e, float(pc), scope, owner, rat, out))
    return rows


def build_narrative(A):
    W, R, S = A.W, A.R, A.S
    prods, days, T, start, as_of = W["prods"], W["days"], W["T"], W["start"], W["as_of"]
    rng = np.random.default_rng([W["seed"], 31337])
    bk = Book(A, rng)
    di, ds = A.di, A.ds
    hero = A.hero
    hp = A.hp
    units, rev, AV = R["units"], R["rev"], R["AV"]
    KAV_E = ent("supplier", KAVERI, "Kaveri Weaves")
    NAR_E = ent("supplier", NARMADA, "Narmada Textiles")
    HERO_E = ent("product", hero.id, f"{hero.name} ({hero.sku})")
    k_fest = next(k for k, p in enumerate(PROMOS) if p[0] == LINEN_FEST)
    fest = A.pstats[k_fest]
    linen = [p for p in prods if p.cat == "Shirts" and p.fabric == "linen"]
    lin_ids = [p.id - 1 for p in linen]

    def prod_e(p):
        return ent("product", p.id, f"{p.name} ({p.sku})")

    # ---- series meetings ----
    build_series(bk)

    # ====================== CHAIN 1: Monsoon Linen Fest ======================
    d_go = D(2026, 7, 14)
    t_go = di(d_go)
    base_u = float(units[lin_ids, t_go - 28:t_go].sum() / 28)
    oh_go = int(R["OH"][lin_ids, t_go].sum())
    plan_u = base_u * 1.8
    cover_plan = oh_go / plan_u if plan_u else 0
    kv_ok, kv_n, _ = ontime(A, KAVERI, D(2026, 5, 15), d_go)
    kv60_ok, kv60_n, _ = ontime(A, KAVERI, d_go - dt.timedelta(days=60), d_go)
    bk.special("m_fest_go", d_go, 15, 0, "Monsoon Linen Fest - go/no-go", "Marketing", [15, 16, 4, 5, 8, 10, 2],
               f"Marketing proposed a 30% 'Monsoon Linen Fest' on linen shirts for 3-17 Aug to ride the monsoon and Raksha Bandhan gifting window. "
               f"Merchandising baseline for the {len(linen)} linen shirt SKUs is {base_u:.0f} units/day; the plan assumes 1.8x ({plan_u:.0f}/day). "
               f"Supply Chain reported {oh_go:,} units on hand across the linen shirts ({cover_plan:.0f} days of cover at plan demand) and flagged that Kaveri Weaves, "
               f"supplier of all of them, had delivered {kv60_ok} of {kv60_n} POs on time in the last 60 days. Cover judged adequate for 1.8x but not for much above 2x. "
               f"Hero SKU {hero.sku} to be watched daily; Marketing to cap banner exposure if cover falls under 7 days. Decision: go ahead.")
    hep = [e for e in A.eps if e["p"] == hp and e["ts"] >= di(D(2026, 7, 25))]
    h_ep = hep[0] if hep else None
    h_ts = h_ep["ts"] if h_ep else di(D(2026, 8, 12))
    h_te = h_ep["te"] if h_ep else h_ts + 5
    lin_so = sorted({e["p"] for e in A.eps if e["p"] in lin_ids and e["ts"] <= di(D(2026, 9, 15)) and e["te"] >= di(D(2026, 8, 3))})
    nb = lost = 0
    for inf in R["oinfo"].values():
        o = inf["o"]
        if D(2026, 8, 3) <= days[o.day] <= D(2026, 8, 31) and o.had_back and any(l[2] in lin_ids for l in inf["lines"]):
            nb += 1
    lost = int(S["lost_units"][lin_ids, di(D(2026, 8, 3)):di(D(2026, 9, 15)) + 1].sum())
    hlost = int(S["lost_units"][hp, di(D(2026, 8, 3)):di(D(2026, 9, 15)) + 1].sum())

    def month_late(y, m):
        v = A.ship_by_month.get((y, m))
        return (v[1] / v[0] * 100) if v and v[0] else 0.0
    jul_l, aug_l, sep_l = month_late(2026, 7), month_late(2026, 8), month_late(2026, 9)
    tcat = ("delivery_delay", "backorder_delay", "order_cancellation")
    def tix_between(d0, d1):
        return sum(1 for x in R["tix"] if x["cat"] in tcat and d0 <= x["ts"].date() <= d1)
    tk_pre = tix_between(D(2026, 7, 13), D(2026, 8, 2))
    tk_post = tix_between(D(2026, 8, 10), D(2026, 8, 30))
    hero_po_aug = next((po for po in S["pos"] if po["p"] == hp and D(2026, 8, 1) <= days[po["ord_t"]] <= D(2026, 8, 31)), None)
    hero_po_id = hero_po_aug["id"] if hero_po_aug else None
    hero_po_delay = R["pdelay"].get(hero_po_id, 0) if hero_po_id else 0
    fest_ev = [evd("promotions", k_fest + 1, f"{LINEN_FEST}: units/day {fest['uplift']:+.0f}% vs prior 2 weeks"),
               evd("inventory_snapshots", f"{hero.id}:{days[h_ts]}", f"{hero.sku} availability 0 from {ds(h_ts)} to {ds(h_te)}")]
    if hero_po_id:
        fest_ev.append(po_label(A, hero_po_id))
    d1 = dict(d=d_go)
    bk.dec(d_go, "Marketing", 15, "Launch 'Monsoon Linen Fest': 30% off linen shirts, 3-17 Aug",
           f"Linen shirt sell-through had softened through July while the Raksha Bandhan gifting window was approaching; a 30% price cut was expected to move "
           f"~{plan_u * 15:,.0f} units over 15 days (1.8x the {base_u:.0f}/day baseline) and win back lapsed buyers. Contribution margin stays positive at 30% off "
           f"(blended unit cost is about {np.mean([p.cost / p.price for p in linen]) * 100:.0f}% of list). Supply cover was checked only against 1.8x demand.",
           "(a) 20% off with a free dupatta on cross-sell, rejected as weaker on shirts; (b) restrict to the 7 non-hero linen shirts, rejected because the hero SKU drives traffic; "
           "(c) wait until after Independence Day, rejected because gifting demand would be missed.",
           [ent("promotion", k_fest + 1, LINEN_FEST), ent("category", 0, "Shirts"), KAV_E, HERO_E],
           f"Plan: 1.8x baseline demand on linen shirts (~{plan_u:.0f} units/day), roughly {inr(plan_u * 15 * np.mean([p.price for p in linen]) * 0.7)} net revenue, "
           f"no stockouts, late-delivery rate steady at July levels.",
           f"Demand ran at {fest['u_pr'] / fest['u_pre']:.1f}x the pre-promo run-rate ({fest['uplift']:+.0f}% vs a planned +80%). {hero.name} reached zero availability on {ds(h_ts)} and stayed there until {ds(h_te)}; "
           f"{len(lin_so)} of {len(linen)} linen shirt SKUs stocked out at some point. {nb} orders were placed on backorder and {lost} units of demand were lost ({hlost} on the hero SKU alone). "
           f"Net revenue over the promo {inr(fest['rev'])}, but gross profit/day was {(fest['gp_day'] / fest['gp_pre'] - 1) * 100:+.0f}% vs the prior two weeks. Late-delivery rate rose from {jul_l:.1f}% (July) to {aug_l:.1f}% (August); "
           f"{tk_post} delay/backorder tickets in the three weeks after launch vs {tk_pre} in the three weeks before.",
           "mixed", D(2026, 9, 1), fest_ev, mkey="m_fest_go", key="d_fest")
    dfest = bk.decs[-1]
    bk.commit(dfest, "Supply Chain to confirm linen shirt cover for 1.8x demand before launch", D(2026, 7, 24), 8, "done", D(2026, 7, 22))
    bk.commit(dfest, "Marketing to take the hero SKU off homepage banners if cover drops below 7 days", D(2026, 8, 5), 15, "missed", D(2026, 8, 6),
              evidence=[evd("inventory_snapshots", f"{hero.id}:{days[h_ts]}", f"{hero.sku} hit zero availability on {ds(h_ts)}")])
    bk.commit(dfest, "Marketing to circulate a daily sell-through dashboard during the promo", D(2026, 8, 3), 16, "done", D(2026, 8, 3))

    # stockout call
    d_so = days[min(h_ts + 1, T - 1)]
    bk.special("m_fest_so", d_so, 9, 30, "Linen Fest - hero SKU stockout call", "Supply Chain", [8, 9, 10, 15, 16, 12, 2],
               f"{hero.name} ({hero.sku}) hit zero availability on {ds(h_ts)}, nine days into the supplier's promised window for the August PO"
               + (f" (PO-{hero_po_id:04d}, {hero_po_aug['qty']} units promised {hero_po_aug['promised']:%d %b})" if hero_po_id else "")
               + f". Demand has run well above plan since launch; {len(lin_so)} linen SKUs are at or near zero and backorders are building. Kaveri Weaves cites dye-house capacity. "
               f"Options discussed: end the promo early, keep it running with hero SKU removed from banners, or ask Kaveri for a part-shipment. Marketing preferred to keep the promo live for the other six linen shirts.")
    bk.dec(d_so, "Supply Chain", 9, f"Keep Linen Fest live to 17 Aug; pull {hero.sku} from banners and ask Kaveri for a part-shipment",
           f"Ending the promo early would strand paid media already booked through 17 Aug and hurt the six non-hero linen shirts that still had stock. Pulling the hero SKU from banners "
           f"limits new backorders; a part-shipment request to Kaveri is the fastest way to get any units before the full PO lands.",
           "End promo early (rejected: media commitments), air-freight from an alternative supplier (rejected: none qualified for the slub yarn spec), accept backorders and do nothing (rejected: cancellation risk).",
           [KAV_E, HERO_E, ent("promotion", k_fest + 1, LINEN_FEST)],
           "Part-shipment of ~150 hero units within 5 days; backorders held below 100 units.",
           f"Kaveri did not part-ship. " + (f"PO-{hero_po_id:04d} arrived {hero_po_delay} days after its promised date; " if hero_po_id else "") +
           f"the hero SKU stayed at zero for {h_te - h_ts + 1} days, {nb} orders went on backorder in August and customer complaints rose.",
           "negative", D(2026, 9, 10), [po_label(A, hero_po_id)] if hero_po_id else [], mkey="m_fest_so")
    dso = bk.decs[-1]
    bk.commit(dso, "Procurement to obtain a written part-shipment commitment from Kaveri Weaves", d_so + dt.timedelta(days=3), 9, "missed", d_so + dt.timedelta(days=4), ents=[KAV_E])
    bk.commit(dso, "CX to email backordered customers with revised dispatch dates", d_so + dt.timedelta(days=4), 19, "done", d_so + dt.timedelta(days=3))

    # post-mortem
    d_pm = D(2026, 8, 28)
    nav_k = next(k for k, p in enumerate(PROMOS) if p[0] == "Navratri Festive Edit")
    dw_k = next(k for k, p in enumerate(PROMOS) if p[0] == "Diwali Dhamaka Sarees")
    nav, dwl = A.pstats[nav_k], A.pstats[dw_k]
    bk.special("m_pm", d_pm, 16, 0, "Monsoon Linen Fest post-mortem", "Leadership", [1, 2, 15, 4, 8, 3, 19, 25],
               f"Review of the Linen Fest. Headline: units/day {fest['uplift']:+.0f}% vs the prior fortnight and {inr(fest['rev'])} net revenue, but the hero SKU was out of stock from {ds(h_ts)} to {ds(h_te)}, "
               f"{len(lin_so)} of {len(linen)} linen SKUs stocked out, {nb} orders went on backorder and {lost} units of demand were lost. Late-delivery rate moved from {jul_l:.1f}% in July to {aug_l:.1f}% in August "
               f"and delay/backorder tickets rose from {tk_pre} to {tk_post}. Root causes: (1) cover was sized for 1.8x while demand ran at {fest['u_pr'] / fest['u_pre']:.1f}x; (2) Kaveri Weaves was already running late and nobody "
               f"re-checked its schedule against the promo window; (3) marketing exposure was not throttled when cover fell. Agreed a mandatory supply-cover sign-off for deep promotions and a written recovery plan from Kaveri.")
    bk.dec(d_pm, "Leadership", 2, "Require a supply-cover sign-off for any promotion deeper than 20% off",
           f"The Linen Fest showed that marketing, merchandising and supply plans were not reconciled: cover was checked once, against a demand multiplier that was {fest['u_pr'] / fest['u_pre'] / 1.8:.1f}x too low, "
           f"and was not revisited when the supplier slipped. A sign-off by Supply Chain at T-14 days with a worst-case multiplier of 2.5x would have flagged the hero SKU.",
           "Cap discounts at 20% (rejected: loses festive competitiveness); weekly promo steering committee (rejected: more meetings, same blind spot).",
           [ent("promotion", k_fest + 1, LINEN_FEST), ent("department", 0, "Supply Chain"), ent("department", 0, "Marketing")],
           "No in-scope stockouts on the next three promotions of 20%+ and a promo calendar shared 3 weeks ahead.",
           f"Applied to Navratri Festive Edit and Diwali Dhamaka Sarees: {len(nav['so'])} of {len(nav['pids'])} and {len(dwl['so'])} of {len(dwl['pids'])} in-scope SKUs touched zero availability (Linen Fest: {len(lin_so)} of {len(linen)}). "
           f"Navratri Festive Edit delivered {nav['uplift']:+.0f}% units/day. The 3-week calendar rule was only met once.",
           "positive" if nav["verdict"] == "positive" else "mixed", D(2026, 11, 8),
           [evd("promotions", nav_k + 1, f"Navratri Festive Edit: units/day {nav['uplift']:+.0f}%"), evd("promotions", k_fest + 1, "Monsoon Linen Fest")],
           mkey="m_pm", key="d_signoff")
    dsg = bk.decs[-1]
    bk.commit(dsg, "Supply Chain to publish the promo cover-check template", D(2026, 9, 4), 8, "done", D(2026, 9, 3))
    bk.commit(dsg, "Marketing to share the promo calendar at least 3 weeks before every launch", D(2026, 9, 15), 15, "missed", D(2026, 9, 16))
    bk.commit(dsg, "CX to email all backordered Linen Fest customers with revised dates", D(2026, 8, 31), 19, "done", D(2026, 8, 30))
    bk.commit(dsg, "Finance to quantify margin leakage and refunds from the Linen Fest", D(2026, 9, 11), 22, "done", D(2026, 9, 10))
    bk.commit(dsg, "Procurement to obtain a written recovery plan from Kaveri Weaves", D(2026, 9, 7), 9, "missed", D(2026, 9, 8), ents=[KAV_E],
              evidence=[po_label(A, hero_po_id)] if hero_po_id else [])

    # ====================== CHAIN 2: Kaveri deterioration + dual sourcing ======================
    kj, kjn, _ = ontime(A, KAVERI, D(2026, 5, 15), D(2026, 6, 30))
    kl, kln, _ = ontime(A, KAVERI, D(2026, 7, 1), D(2026, 7, 31))
    ka, kan, kad = ontime(A, KAVERI, D(2026, 8, 1), D(2026, 8, 31))
    k_pre = (kj / kjn * 100) if kjn else 0
    kav_late = sorted([(R["pdelay"].get(r[0], 0), r[0]) for r in R["pos"] if r[2] == KAVERI and R["pdelay"].get(r[0], 0) >= 7], reverse=True)
    kav_ev = [po_label(A, pid) for _, pid in kav_late[:4]]
    d_sup = D(2026, 9, 8)
    bk.special("m_kav", d_sup, 11, 0, "Supplier performance review - Kaveri Weaves", "Supply Chain", [8, 9, 11, 10, 5, 2],
               f"Kaveri Weaves on-time delivery by promised month: May-Jun {k_pre:.0f}% ({kj}/{kjn}), Jul {kl / kln * 100 if kln else 0:.0f}% ({kl}/{kln}), Aug {ka / kan * 100 if kan else 0:.0f}% ({ka}/{kan}); "
               f"late POs in August averaged {kad:.1f} days late. Repeated reasons given: dye-house capacity and yarn allocation. Kaveri supplies {sum(1 for p in prods if p.sup == KAVERI)} SKUs including the hero linen shirt "
               f"and accounts for a large share of shirts revenue. Procurement has now chased PO-{kav_late[0][1]:04d} and PO-{kav_late[1][1]:04d} more than three times. "
               f"Agreed to move Kaveri to formal watch status, ask for a written recovery plan, and start evaluating alternative linen sources." if len(kav_late) > 1 else "Kaveri review.")
    k_sep, kn_sep, _ = ontime(A, KAVERI, D(2026, 10, 1), as_of)
    bk.dec(d_sup, "Supply Chain", 8, "Place Kaveri Weaves on formal performance watch and request a recovery plan",
           f"On-time delivery fell from {k_pre:.0f}% (May-Jun) to {ka / kan * 100 if kan else 0:.0f}% in August, directly contributing to the Linen Fest stockout and backorders. "
           f"Kaveri remains our only qualified source for the slub-yarn hero shirt, so a termination threat is not credible yet; watch status adds weekly scorecards and a written plan.",
           "Do nothing and rely on goodwill (rejected); impose penalty clauses immediately (deferred: no leverage while single-sourced); move all linen to Narmada Textiles (rejected for now: capacity and yarn spec).",
           [KAV_E, HERO_E], "Written recovery plan within 14 days; on-time rate back above 80% for POs promised from 1 October.",
           f"No written plan was received. On-time rate for POs promised from 1 Oct is {k_sep / kn_sep * 100 if kn_sep else 0:.0f}% ({k_sep}/{kn_sep}) as of {as_of:%d %b}.",
           "negative", D(2026, 11, 3), kav_ev, mkey="m_kav", key="d_watch")
    dw = bk.decs[-1]
    bk.commit(dw, "Procurement to run a weekly Kaveri on-time scorecard and share it with the COO", D(2026, 9, 15), 9, "done", D(2026, 9, 14))
    bk.commit(dw, "Supplier Quality to audit Kaveri's dye-house capacity at Erode", D(2026, 9, 25), 11, "done", D(2026, 9, 24), ents=[KAV_E])

    # sourcing options workshop + dual-source decision
    narm_ok, narm_n, _ = ontime(A, NARMADA, D(2026, 5, 15), D(2026, 9, 18), prod_sup=NARMADA)
    bk.special("m_opts", D(2026, 9, 18), 14, 0, "Linen sourcing options workshop", "Supply Chain", [8, 9, 11, 4, 5, 7, 3],
               f"Evaluated three options for linen shirting: stay single-source with Kaveri Weaves (Erode), add Narmada Textiles (Surat) as a second source, or move to Coimbatore Fabrics. "
               f"Narmada has delivered {narm_ok} of {narm_n} POs on time since May on its current rayon/cotton lines, quotes a 12-day lead and a ~4% higher landed cost, and its linen trial lot passed shrinkage and GSM checks. "
               f"Coimbatore only has trouser looms. Narmada confirmed 3,000 m/month of linen capacity, enough for roughly half of linen replenishment but not the hero SKU's slub yarn. Recommended dual-sourcing, subject to leadership sign-off.")
    d_dual = D(2026, 9, 22)
    bk.special("m_dual", d_dual, 17, 0, "Dual-sourcing decision - linen shirting", "Leadership", [1, 2, 3, 8, 9, 4, 25],
               "Leadership reviewed the sourcing workshop and the Kaveri scorecard. Decided to dual-source non-hero linen SKUs with Narmada Textiles from 1 October while keeping the hero SKU with Kaveri pending an 8-week sampling programme. "
               "CFO accepted the ~4% cost premium as cheaper than lost sales. Kaveri to be told directly.")
    nd_ok, nd_n, _ = ontime(A, NARMADA, D(2026, 10, 1), as_of, prod_sup=KAVERI)
    ko_ok, ko_n, _ = ontime(A, KAVERI, D(2026, 10, 1), as_of, prod_sup=KAVERI)
    dual_ct = sum(1 for p in prods if p.dual)
    dual_so = [e for e in A.eps if prods[e["p"]].dual and e["ts"] >= di(D(2026, 10, 1))]
    narm_pos = [r[0] for r in R["pos"] if r[2] == NARMADA and prods[r[3] - 1].sup == KAVERI][:3]
    bk.dec(d_dual, "Leadership", 1, "Dual-source linen: move ~50% of replenishment on 18 non-hero linen SKUs to Narmada Textiles from 1 Oct",
           f"Kaveri's on-time rate was {ka / kan * 100 if kan else 0:.0f}% in August versus {narm_ok / narm_n * 100 if narm_n else 0:.0f}% for Narmada on comparable lines, and Narmada quotes a 12-day lead against Kaveri's 14. "
           f"The ~4% landed-cost premium on the transferred volume (about {inr(0.04 * sum(p.cost * p.rate_u * 365 * 0.5 for p in prods if p.dual))} a year) is small next to the {lost} units of linen demand lost in August. "
           f"The hero slub-yarn shirt stays with Kaveri because Narmada cannot yet match the yarn and would need an 8-week sampling cycle.",
           "(a) Switch all linen to Narmada, rejected: 3,000 m/month capacity cannot cover the hero SKU and the yarn spec is unproven. (b) Coimbatore Fabrics, rejected: trouser looms only, no shirting capability. "
           "(c) Stay single-source with penalty clauses, rejected: no leverage while Kaveri is the only source.",
           [KAV_E, NAR_E, ent("category", 0, "Shirts")],
           "Halve linen-shirt stockout days by November and lift blended linen on-time delivery above 80%.",
           f"Since 1 Oct Narmada delivered {nd_ok} of {nd_n} dual-source POs on time versus {ko_ok} of {ko_n} for Kaveri on the same SKU family. {len(dual_so)} stockout episodes on dual-sourced SKUs since 1 Oct. "
           f"The hero SKU remains exposed to Kaveri.",
           "mixed", D(2026, 11, 5), [po_label(A, pid) for pid in narm_pos] + kav_ev[:1], mkey="m_dual", key="d_dual")
    dd_ = bk.decs[-1]
    bk.commit(dd_, "Procurement to place first Narmada linen POs for the 18 dual-source SKUs", D(2026, 10, 1), 9, "done", D(2026, 10, 1), ents=[NAR_E])
    bk.commit(dd_, "Narmada Textiles to deliver a 600 m trial lot of slub-yarn linen for hero SKU sampling", D(2026, 10, 20), 11, "done", D(2026, 10, 18), supplier=True, ents=[NAR_E],
              made=dt.datetime(2026, 9, 22, 18, 0, tzinfo=IST))
    bk.commit(dd_, "Merchandising to complete the 8-week hero SKU sampling with Narmada", D(2026, 12, 5), 4, "open", None, ents=[NAR_E, HERO_E])

    # Kaveri call + supplier commitments
    d_call = D(2026, 9, 24)
    bk.special("m_kcall", d_call, 12, 0, "Kaveri Weaves escalation call", "Supply Chain", [8, 9, 11, 2],
               "Call with Kaveri Weaves' proprietor. Kaveri acknowledged the August slippage, blamed dye-house capacity, and committed to a 10-day lead time on all POs placed from 1 October (down from 14 days) "
               "and to commission a second dye-house shift by 30 September. Procurement told Kaveri that dual-sourcing of non-hero linen had been approved and that compliance would be tracked PO by PO.")
    oct_pos = [r for r in R["pos"] if r[2] == KAVERI and r[6] >= D(2026, 10, 1) and r[9] != "cancelled"]
    breach = next((r for r in oct_pos if r[8] is not None and (r[8] - r[6]).days > 10), None)
    oct_recv = [r for r in oct_pos if r[8] is not None]
    oct_le10 = sum(1 for r in oct_recv if (r[8] - r[6]).days <= 10)
    avg_lead = (sum((r[8] - r[6]).days for r in oct_recv) / len(oct_recv)) if oct_recv else 0
    oct_open_late = [r for r in oct_pos if r[8] is None and r[7] < as_of]
    # decision accompanying the call: reorder points
    dd2 = bk.decs[-1]
    bk.commit(dd_, "Kaveri Weaves to deliver every PO placed from 1 Oct within 10 days of order date", D(2026, 10, 1), 9,
              "missed", (breach[8] if breach else D(2026, 10, 20)), supplier=True, ents=[KAV_E],
              made=dt.datetime(2026, 9, 24, 12, 40, tzinfo=IST), mkey="m_kcall",
              evidence=([po_label(A, breach[0])] if breach else []) + [po_label(A, r[0]) for r in oct_open_late[:2]],
              outcome=f"Missed: of {len(oct_recv)} Kaveri POs placed since 1 Oct and already received, only {oct_le10} arrived within 10 days (average lead {avg_lead:.1f} days); {len(oct_open_late)} more are overdue.")
    bk.commit(dd_, "Kaveri Weaves to commission a second dye-house shift at Erode", D(2026, 9, 30), 11, "missed", D(2026, 10, 8), supplier=True, ents=[KAV_E],
              made=dt.datetime(2026, 9, 24, 12, 45, tzinfo=IST), mkey="m_kcall",
              outcome="Missed: Supplier Quality's 8 Oct visit found the second shift not yet staffed; Kaveri promised mid-November.")

    # reorder point decision
    d_rp = D(2026, 9, 25)
    hero_cover_now = float(R["AV"][hp, T - 1]) / max(0.1, float(units[hp, T - 28:].sum() / 28))
    bk.dec(d_rp, "Supply Chain", 10, f"Cut linen reorder points to match Kaveri's promised 10-day lead (hero SKU {hero.sku}: 163 to 120 units)",
           f"Kaveri committed on 24 Sep to a 10-day lead from 1 October. Reorder points were recalculated at demand x (lead + 0.9 days safety) which lowers the hero SKU's point from 163 to 120 and releases working capital. "
           f"Planning accepted the commitment at face value because Procurement could not model Kaveri's reliability.",
           "Keep the 14-day lead assumption (rejected: ties up cash and contradicts Kaveri's commitment); add a flat 3-day buffer (deferred).",
           [KAV_E, HERO_E], "Release ~110 units of safety stock on the hero SKU with no change in stockout days.",
           f"The assumption did not hold: Kaveri's average actual lead on October POs was {avg_lead:.1f} days" + (f" ({len(oct_open_late)} more overdue)" if oct_open_late else "") + f". On {as_of:%d %b} the hero SKU has {int(R['AV'][hp, T - 1])} units available ({hero_cover_now:.1f} days of cover) with the next Kaveri PO still a week away.",
           "negative", as_of - dt.timedelta(days=1), [evd("products", hero.id, f"{hero.sku} reorder point {hero.rp_s}")] + [po_label(A, r[0]) for r in oct_open_late[:1]],
           mkey=None, key="d_rp")
    bk.commit(bk.decs[-1], "Inventory Planner to re-run reorder points for all Kaveri SKUs using observed (not promised) lead time", D(2026, 10, 30), 10, "open", None)

    # Nov 3 checkpoint
    d_chk = D(2026, 11, 3)
    hero_open = [po for po in S["pos"] if po["p"] == hp and po["recv_t"] > T - 1 and not po["cancelled"]]
    hpo = hero_open[0] if hero_open else None
    bk.special("m_chk", d_chk, 11, 0, "Kaveri commitment checkpoint", "Supply Chain", [8, 9, 11, 10, 2],
               f"Checkpoint on Kaveri's 1 October commitments. Of {len(oct_recv)} POs placed since then and already received, {oct_le10} met the 10-day lead (average actual lead {avg_lead:.1f} days); "
               f"{len(oct_open_late)} open POs are past their promised date. The second dye-house shift is still not staffed. Narmada's dual-source POs: {nd_ok} of {nd_n} on time. "
               f"Agreed to escalate to Kaveri's proprietor with a penalty-clause addendum and to accelerate hero SKU sampling with Narmada.")
    bk.dec(d_chk, "Supply Chain", 8, "Escalate Kaveri breach: penalty-clause addendum and accelerated hero SKU sampling with Narmada",
           f"Kaveri missed its own 10-day commitment on {len(oct_recv) - oct_le10} of {len(oct_recv)} received POs and has {len(oct_open_late)} overdue. Dual-sourcing protects non-hero SKUs but the hero SKU "
           f"({hero.sku}, ~{units[hp, T - 28:].sum() / 28:.0f} units/day) is still single-sourced. A penalty clause gives Procurement leverage without ending the relationship before an alternative is proven.",
           "Terminate Kaveri (rejected: hero SKU has no qualified alternative); accept status quo (rejected: repeated breaches); air-freight yarn to Narmada (rejected: cost).",
           [KAV_E, NAR_E, HERO_E], "Penalty addendum signed by 14 Nov; hero SKU Narmada sample approved by 5 Dec; Kaveri on-time above 75% for POs promised in December.",
           None, "pending", None, [po_label(A, r[0]) for r in oct_open_late[:2]], mkey="m_chk", key="d_escalate")
    de = bk.decs[-1]
    bk.commit(de, "Sign penalty-clause addendum with Kaveri Weaves", D(2026, 11, 14), 8, "open", None, ents=[KAV_E])
    bk.commit(de, "Share weekly Kaveri on-time scorecard with the COO", D(2026, 11, 7), 9, "open", None, ents=[KAV_E])

    # ====================== CHAIN 3: hero inventory risk now ======================
    d_wh = D(2026, 11, 6)
    t_wh = di(d_wh)
    av_wh = int(R["AV"][hp, t_wh])
    d28 = float(units[hp, T - 28:].sum() / 28)
    hero_po_txt = (f"PO-{hpo['id']:04d} ({hpo['qty']} units, ordered {days[hpo['ord_t']]:%d %b}, promised {hpo['promised']:%d %b})" if hpo else "no open PO")
    bk.special("m_wh", d_wh, 15, 0, "Wholesale enquiry triage", "Merchandising", [4, 5, 10, 2, 25],
               f"A wholesale buyer (Rangoli Retail Chain, simulated) asked for 200 units of {hero.name} by 24 Nov. Hero SKU availability is {av_wh} units against recent demand of ~{d28:.0f} units/day; "
               f"{hero_po_txt}. Kaveri's recent lead times mean the PO could slip. Merchandising favours accepting a smaller first tranche; Supply Chain wants to see the PO land first. No decision taken; revisit after the 9 Nov ops review.")
    bk.dec(d_wh, "Merchandising", 4, "Hold the 200-unit wholesale enquiry for the hero shirt until the Kaveri PO is confirmed",
           f"Accepting 200 units would consume more than the {av_wh} units available and compete with retail demand of ~{d28:.0f}/day until {('PO-%04d' % hpo['id']) if hpo else 'the next PO'} lands; any Kaveri slippage would "
           f"create backorders on a hero SKU for the second time in four months. Wholesale margin is also ~12 points lower than retail.",
           "Accept in full and backorder (rejected: repeat of August); accept 80 units now and 120 after PO receipt (under discussion); decline (rejected: relationship value).",
           [HERO_E, KAV_E], "Clear response to the buyer within a week with a committed quantity and date.", None, "pending", None,
           ([po_label(A, hpo["id"])] if hpo else []), mkey="m_wh", key="d_wholesale")
    bk.commit(bk.decs[-1], "Merchandising to reply to Rangoli Retail Chain with a quantity-and-date offer", D(2026, 11, 12), 4, "open", None)
    bk.commit(bk.decs[-1], "Supply Chain to get Kaveri's written confirmation of the promised receipt date", D(2026, 11, 9), 9, "open", None, ents=[KAV_E],
              evidence=([po_label(A, hpo["id"])] if hpo else []))

    # ====================== promotion decisions (filler, data-driven) ======================
    for k, (name, s, e, pc, scope, fabs, up, owner) in enumerate(PROMOS):
        if name == LINEN_FEST:
            continue
        st = A.pstats.get(k)
        if not st:
            continue
        what = (scope or "sitewide") + (f" ({'/'.join(fabs)})" if fabs else "")
        dd0 = s - dt.timedelta(days=int(rng.integers(7, 15)))
        ratio = np.mean([prods[i].cost / prods[i].price for i in st["pids"]])
        m_after = (1 - ratio / (1 - pc / 100.0)) * 100
        plan = max(1.15, up * float(rng.uniform(0.9, 1.1))) if st["verdict"] != "negative" else float(rng.uniform(1.4, 1.6))
        status = st["verdict"]
        out_d = e + dt.timedelta(days=int(rng.integers(5, 12)))
        if out_d > as_of:
            status = "pending"
        txt = (f"Units/day {st['u_pr']:.1f} vs {st['u_pre']:.1f} before ({st['uplift']:+.0f}%, plan +{(plan - 1) * 100:.0f}%); {inr(st['rev'])} net revenue; "
               f"gross margin {st['margin']:.1f}% vs {st['margin_pre']:.1f}% before; {inr(st['disc'])} of discount given."
               + (f" {len(st['so'])} in-scope SKUs stocked out ({st['lost']} units of demand lost)." if st["so"] else "")
               + {"positive": " Repeat next year.", "negative": " Margin given away was not recovered; do not repeat in this form.", "mixed": " Keep the mechanic, tighten scope."}[st["verdict"]])
        if status == "pending":
            txt = None
        bk.dec(dd0, "Marketing", owner, f"Run '{name}': {pc}% off {what}, {s:%d %b}-{e:%d %b}",
               rng.choice([
                   f"Baseline {what} run-rate is {st['u_pre']:.1f} units/day. A {pc}% price cut takes unit margin from ~{(1 - ratio) * 100:.0f}% to ~{m_after:.0f}%, which Finance accepts if volume rises by at least {max(15, int((1 / (m_after / ((1 - ratio) * 100)) - 1) * 100) + 5)}%.",
                   f"Inventory cover on {what} is healthy and the previous promotion in this category cleared stock without stockouts; a {pc}% offer is the lowest depth that tested above breakeven in the Finance model.",
                   f"CRM has {int(rng.integers(8, 30))}k lapsed buyers in the segment; a time-boxed {pc}% offer gives the campaign a clear hook and a measurable lift against {st['u_pre']:.1f} units/day."]).item(),
               "Smaller discount with free shipping; bundle offer; no promotion and rely on organic demand.",
               [ent("promotion", k + 1, name)] + ([ent("category", 0, scope)] if scope else []),
               f"Plan: {plan:.2f}x baseline units over {st['nd']} days at a blended margin of ~{m_after:.0f}%.", txt, status,
               (out_d if status != "pending" else None), [evd("promotions", k + 1, f"{name}: units/day {st['uplift']:+.0f}%")])
        dcur = bk.decs[-1]
        bk.commit(dcur, f"Merchandising to confirm stock cover for '{name}'", s - dt.timedelta(days=4), 4 if scope not in ETHNIC else 6)
        bk.commit(dcur, f"Marketing to publish creatives and CRM sends for '{name}'", s - dt.timedelta(days=2), owner)
        if rng.random() < 0.55:
            bk.commit(dcur, f"Finance to report margin outcome for '{name}' within 10 days of close", e + dt.timedelta(days=10), 23)
        if status != "pending":
            verdict_txt = {"positive": "repeat with the same depth and scope next season",
                           "negative": "retire this mechanic and test a shallower offer with free shipping instead",
                           "mixed": "repeat with a narrower scope and a stock-cover check"}[status]
            rd = out_d + dt.timedelta(days=int(rng.integers(2, 6)))
            if rd <= as_of:
                bk.dec(rd, "Marketing", 15, f"Post-promo review of '{name}': {verdict_txt.split(' with')[0].split(' and')[0]}",
                       f"Review of '{name}' after close: units/day {st['uplift']:+.0f}% versus the prior fortnight at {pc}% off, with margin {st['margin']:.1f}% against {st['margin_pre']:.1f}% before. "
                       f"Recommendation: {verdict_txt}.",
                       "Repeat unchanged; drop the category from the promotional calendar.", [ent("promotion", k + 1, name)],
                       "Calendar for the next season updated within two weeks.",
                       "Calendar updated; recommendation adopted." if status != "mixed" else "Calendar updated with a narrower scope.",
                       "positive" if rd + dt.timedelta(days=21) <= as_of else "pending", (rd + dt.timedelta(days=21)) if rd + dt.timedelta(days=21) <= as_of else None,
                       [evd("promotions", k + 1, name)])
                bk.commit(bk.decs[-1], f"Marketing to update the promotional calendar with the '{name}' learnings", rd + dt.timedelta(days=12), 15)
                bk.commit(bk.decs[-1], f"Category Planner to adjust cover targets for {what} promotions", rd + dt.timedelta(days=10), 7)

    # ====================== PO expedite / stockout / markdown / carrier / CX / misc ======================
    late_pos = sorted([(R["pdelay"].get(r[0], 0), r[0]) for r in R["pos"] if r[9] == "received" and R["pdelay"].get(r[0], 0) >= 6 and r[2] != KAVERI], reverse=True)[:26]
    for dly, pid in late_pos:
        row = R["pos"][pid - 1]
        p = prods[row[3] - 1]
        sup = SUP[row[2]]
        d0 = row[7] + dt.timedelta(days=2)
        if d0 > as_of:
            continue
        got = (row[8] - d0).days
        st = "positive" if got <= 6 else ("mixed" if got <= 12 else "negative")
        bk.dec(d0, "Supply Chain", 9, f"Expedite PO-{pid:04d} ({p.sku}) with {sup[2]}",
               f"{p.name} had {int(R['AV'][p.id - 1, max(0, di(d0))])} units available on {d0:%d %b} against ~{max(0.3, units[p.id - 1, max(0, di(d0) - 28):max(1, di(d0))].sum() / 28):.1f} units/day demand; the PO was already 2 days past promise. "
               f"Request: part-shipment or road freight at {sup[2]}'s cost.",
               "Wait for the full lot; re-source from another supplier (not qualified); cancel and re-order (would restart the lead time).",
               [ent("supplier", sup[0], sup[2]), prod_e(p)], "Receipt within 5 days of the call.",
               f"PO-{pid:04d} was received {got} days after the expedite call ({dly} days after its original promise).", st,
               row[8], [po_label(A, pid)])
        bk.commit(bk.decs[-1], f"Procurement to confirm revised dispatch date with {sup[2]}", d0 + dt.timedelta(days=2), 9)
        bk.commit(bk.decs[-1], f"Inventory Planner to report revised cover for {p.sku} in the next ops review", d0 + dt.timedelta(days=7), 10)
    # stockout watchlist decisions
    cand = sorted([e for e in A.eps if e["n"] >= 3 and e["p"] != hp and e["ts"] < T - 3], key=lambda e: -prods[e["p"]].rate)[:24]
    for ep in cand:
        p = prods[ep["p"]]
        d0 = days[min(ep["ts"] + 2, T - 1)]
        st = "positive" if ep["n"] <= 8 else "mixed"
        bk.dec(d0, "Supply Chain", 10, f"Add {p.sku} to the stockout watchlist and bring forward its next PO",
               f"{p.name} reached zero availability on {ds(ep['ts'])} with ~{p.rate_u:.1f} units/day of demand; each stocked-out day loses roughly {inr(p.rate_u * p.price * 0.55)} of sales. "
               f"Reorder logic is only triggered at the point, so a watchlist adds a daily check until cover exceeds lead time.",
               "Raise the reorder point by 25% (needs a full-category review); do nothing.",
               [prod_e(p), ent("supplier", p.sup, SUP[p.sup][2])], "Back in stock within a week and no repeat in the next quarter.",
               f"Stock-out lasted {ep['n']} days (to {ds(ep['te'])}); " + ("no repeat since." if not any(e2["p"] == ep["p"] and e2["ts"] > ep["te"] for e2 in A.eps) else "it recurred later."),
               st, days[min(ep["te"] + 3, T - 1)], [evd("inventory_snapshots", f"{p.id}:{days[ep['ts']]}", f"{p.sku} availability 0 from {ds(ep['ts'])} for {ep['n']} days")])
        bk.commit(bk.decs[-1], f"Inventory Planner to review {p.sku} cover weekly until the next receipt", d0 + dt.timedelta(days=14), 10)
        bk.commit(bk.decs[-1], f"Procurement to confirm {SUP[p.sup][2]}'s next slot for {p.sku}", d0 + dt.timedelta(days=5), 9)
    # markdown / excess
    fin = R["AV"][:, T - 1]
    d28s = units[:, T - 28:].sum(axis=1) / 28.0
    ex = sorted([(float(fin[i]) / max(0.05, float(d28s[i])), i) for i in range(W["N"]) if fin[i] >= 60 and prods[i].life in ("clearance", "core", "seasonal")], reverse=True)
    ex = [x for x in ex if x[0] > 100][:16]
    for j, (cov, i) in enumerate(ex):
        p = prods[i]
        d0 = D(2026, 10, 12) + dt.timedelta(days=int(rng.integers(0, 24)))
        st = "pending" if d0 > D(2026, 10, 25) else "mixed"
        bk.dec(d0, "Merchandising", int(rng.choice([4, 6, 7])), f"Mark down {p.sku} by 20% to clear excess stock",
               f"{p.name} has {int(fin[i])} units on hand against ~{d28s[i]:.1f} units/day demand ({cov:.0f} days of cover), tying up about {inr(fin[i] * p.cost)} of working capital. "
               f"A 20% markdown still clears at {(1 - p.cost / (p.price * 0.8)) * 100:.0f}% margin.",
               "Bundle with a fast mover; return to supplier (not permitted by terms); hold for next season (carries storage cost).",
               [prod_e(p)], f"Clear at least 60% of the stock within 8 weeks.",
               None if st == "pending" else f"Sold {int(units[i, di(d0):].sum())} units since the markdown; {int(fin[i])} remain, so the markdown moved stock but not enough to clear it.", st,
               None if st == "pending" else as_of, [evd("inventory_snapshots", f"{p.id}:{days[T - 1]}", f"{p.sku}: {int(fin[i])} units on hand, {cov:.0f} days of cover")])
        bk.commit(bk.decs[-1], f"Merchandising to schedule the {p.sku} markdown on the site and marketplaces", d0 + dt.timedelta(days=3), 6)
        bk.commit(bk.decs[-1], f"Finance to track working capital released from {p.sku}", d0 + dt.timedelta(days=30), 23)
    # carriers
    xb = [(x["sh"], x) for x in R["ship_info"] if x["sh"] and x["carrier"] == "Xpressbees" and D(2026, 10, 12) <= days[min(x["sh"]["att"], T - 1)] <= D(2026, 10, 19)]
    xb_f = sum(1 for sh, _ in xb if sh["failed1"])
    allf = [x for x in R["ship_info"] if x["sh"] and D(2026, 10, 12) <= days[min(x["sh"]["att"], T - 1)] <= D(2026, 10, 19) and x["carrier"] != "Xpressbees"]
    af = sum(1 for x in allf if x["sh"]["failed1"])
    xb_rate = xb_f / len(xb) * 100 if xb else 0
    oth_rate = af / len(allf) * 100 if allf else 0
    bk.dec(D(2026, 10, 21), "Operations", 13, "Cap Xpressbees at 10% of volume until failed-delivery rate normalises",
           f"In the Navratri week (12-19 Oct) Xpressbees failed {xb_rate:.1f}% of first attempts ({xb_f} of {len(xb)}) against {oth_rate:.1f}% for the other carriers, driving a spike in failed-delivery tickets and return-to-origin parcels.",
           "Drop Xpressbees entirely (rejected: lose coverage in 40 pin codes); keep volume and demand SLA credits (rejected: customers bear the pain).",
           [ent("carrier", 0, "Xpressbees")], "First-attempt failure under 4% within two weeks of the cap.",
           None, "pending", None, [evd("shipments", 0, f"Xpressbees failed {xb_f} of {len(xb)} first attempts, 12-19 Oct")])
    bk.commit(bk.decs[-1], "Logistics to reallocate Xpressbees volume to Delhivery and BlueDart", D(2026, 10, 26), 13, "done", D(2026, 10, 27))
    bk.commit(bk.decs[-1], "Logistics to obtain a root-cause note from Xpressbees", D(2026, 11, 2), 13, "open", None)
    bd = [x for x in R["ship_info"] if x["carrier"] == "BlueDart" and x["status"] == "delivered"]
    bd_l = sum(1 for x in bd if x["late_days"] > 0) / max(1, len(bd)) * 100
    ot = [x for x in R["ship_info"] if x["carrier"] != "BlueDart" and x["status"] == "delivered"]
    ot_l = sum(1 for x in ot if x["late_days"] > 0) / max(1, len(ot)) * 100
    bk.dec(D(2026, 6, 24), "Operations", 13, "Route orders above INR 3,500 to BlueDart",
           f"BlueDart's late rate on deliveries so far is {bd_l:.1f}% against {ot_l:.1f}% for other carriers; high-value orders drive the most expensive complaints and refunds, so the ~INR 18 per parcel premium is justified.",
           "Keep carrier allocation by pin code only; negotiate SLA credits with the current carriers.", [ent("carrier", 0, "BlueDart")],
           "Late rate on orders above INR 3,500 under 6%.", f"BlueDart finished the period at {bd_l:.1f}% late versus {ot_l:.1f}% for the rest.", "positive", D(2026, 10, 1))
    bk.commit(bk.decs[-1], "Operations to configure rate-card routing rules for BlueDart", D(2026, 7, 3), 13, "done", D(2026, 7, 2))
    # Surat Rayon quality
    srm_items = [r for r in R["returns"] if prods[r[3] - 1].sup == SURAT_RAYON]
    srm_q = sum(1 for r in srm_items if r[5] == "quality_defect")
    allq = sum(1 for r in R["returns"] if r[5] == "quality_defect")
    srm_u = float(sum(units[p.id - 1].sum() for p in prods if p.sup == SURAT_RAYON))
    oth_u = float(units.sum()) - srm_u
    srm_rr = len(srm_items) / srm_u * 100 if srm_u else 0
    oth_rr = (len(R["returns"]) - len(srm_items)) / oth_u * 100 if oth_u else 0
    d_q = D(2026, 8, 18)
    bk.dec(d_q, "Customer Experience", 21, "Require pre-shipment inspection reports from Surat Rayon Mills on every lot",
           f"Return rate on Surat Rayon Mills products is {srm_rr:.1f}% of units sold versus {oth_rr:.1f}% for the rest of the catalogue, and {srm_q} of the {allq} quality-defect returns trace to them. "
           f"Defects cluster in stitching and shade variation on rayon dresses.",
           "Stop buying (rejected: dresses are 11% of revenue); inspect on receipt only (rejected: too late to avoid refunds).", [ent("supplier", SURAT_RAYON, "Surat Rayon Mills")],
           "Halve the quality-defect return rate on the supplier's SKUs within a quarter.",
           f"Quality-defect returns on the supplier's SKUs: {srm_q} total; the report requirement was met on 4 of 6 lots since September.", "mixed", D(2026, 11, 2),
           [evd("returns", srm_items[0][0] if srm_items else 0, f"{srm_q} quality-defect returns on Surat Rayon Mills SKUs")])
    bk.commit(bk.decs[-1], "Supplier Quality to agree the inspection checklist with Surat Rayon Mills", D(2026, 8, 31), 11, "done", D(2026, 8, 29), ents=[ent("supplier", SURAT_RAYON, "Surat Rayon Mills")])
    bk.commit(bk.decs[-1], "Surat Rayon Mills to attach inspection reports to every shipment from 1 Sep", D(2026, 9, 1), 11, "missed", D(2026, 9, 25), supplier=True, ents=[ent("supplier", SURAT_RAYON, "Surat Rayon Mills")],
              outcome="Missed: reports were missing on two of six lots shipped in September.")

    # supplier selection history (before the window)
    sel = [
        (D(2023, 5, 18), "Merchandising", 4, KAVERI, "Select Kaveri Weaves (Erode) as primary linen and cotton shirting supplier",
         "Kaveri quoted the lowest landed cost of three shortlisted mills (about 6% below Narmada and 9% below Coimbatore), delivered 92% of a six-week trial on time and uniquely offered the slub yarn used for the Indigo hero shirt. Supplier Quality liked the dye-lot consistency.",
         "Narmada Textiles (higher cost, no slub yarn) and Coimbatore Fabrics (no shirting looms) were shortlisted.", "mixed",
         f"Served well until mid-2026 (on-time {k_pre:.0f}% in May-Jun) but reliability fell to {ka / kan * 100 if kan else 0:.0f}% by August and single-sourcing became a risk."),
        (D(2024, 2, 5), "Supply Chain", 8, NARMADA, "Onboard Narmada Textiles (Surat) as a rayon and cotton dress supplier",
         "Narmada offered a 12-day lead, 8% on-time-failure history in audits and capacity headroom for dress fabrics during the monsoon season. Two reference customers confirmed consistent quality.",
         "Surat Rayon Mills (already used) and Ludhiana Apparel Hub were considered for the additional volume.", "positive",
         f"Delivered {narm_ok} of {narm_n} POs on time since May; became the natural second source for linen."),
        (D(2024, 1, 18), "Merchandising", 4, SURAT_RAYON, "Select Surat Rayon Mills as primary rayon dress supplier",
         "Lowest cost per dress (about 11% below the next quote) and an 11-day lead, which allowed lean opening orders for new prints.",
         "Narmada Textiles (cost +11%) and Ludhiana Apparel Hub (lead 16 days).", "negative",
         f"Return rate on the supplier's SKUs is {srm_rr:.1f}% vs {oth_rr:.1f}% for the rest, mostly quality-related; savings were eaten by refunds."),
        (D(2023, 8, 10), "Merchandising", 6, 5, "Select Bhagalpur Silk Looms for tussar and mulberry silk sarees",
         "Authentic handloom tussar with GI-tag provenance, price 7% below Varanasi for equivalent weight, and willingness to accept 40-piece minimums.",
         "Varanasi Brocade House (kept for brocade and dupattas).", "positive", "On-time rate stayed around 86% with low defect returns on sarees."),
        (D(2022, 9, 5), "Merchandising", 5, 7, "Select Ludhiana Denimworks for denim shirts and trousers",
         "Best washed-denim finish in sampling, 12-day lead and ability to run 300-piece lots; two competitors failed colour-fastness tests.",
         "Panipat Loom Works (cotton only) and an Ahmedabad mill (higher cost).", "positive", "Consistent quality; denim is a reliable core category."),
        (D(2023, 3, 1), "Merchandising", 6, 4, "Select Jaipur Block Prints for hand block-printed kurtas",
         "Differentiated prints at 15-20% better margin than screen-printed alternatives; artisans can scale to festive volumes with 3 weeks' notice.",
         "Lucknow Chikan Arts for volume (kept for chikankari only).", "mixed", "Early deliveries slipped but on-time rate improved from 72% in May to about 90% by October."),
    ]
    for (d0, dept, own, sid_, title, rat, alts, st, act) in sel:
        bk.dec(d0, dept, own, title, rat, alts, [ent("supplier", sid_, SUP[sid_][2])], None, act, st, as_of - dt.timedelta(days=3), [], pre_window=True)

    # ===== generic ops / CX / finance / merchandising decisions grounded in numbers =====
    def mtot(t0, t1):
        return float(R["day_rev"][t0:t1 + 1].sum())
    q2 = mtot(di(D(2026, 5, 15)), di(D(2026, 6, 30)))
    gens = []
    cx_dec = [
        (D(2026, 6, 10), 19, "Add an interactive size guide to Dresses and Trousers product pages",
         "Size/fit is the largest return reason and Dresses/Trousers return at ~1.5x the catalogue average. A model-measurement table and fit notes cost little and test well in A/B at other D2C brands.",
         "Free size exchange only; reduce size options.", "Cut fit-related returns on both categories by 15% within 8 weeks."),
        (D(2026, 7, 8), 20, "Send proactive delay emails when a shipment misses its first promised milestone",
         "Where-is-my-order and delay tickets dominate volume. Telling customers before they ask converts a ticket into a notification and protects CSAT.",
         "Do nothing; staff the queue.", "Reduce delivery-delay tickets by a fifth."),
        (D(2026, 8, 25), 19, "Offer store-credit with 10% bonus for backorder cancellations",
         "The Linen Fest produced cancellations from customers waiting over a week. Store credit with a bonus retains the sale without discounting.",
         "Cash refunds only.", "Retain at least a third of cancelled backorder value as credit."),
        (D(2026, 9, 14), 19, "Create a priority escalation lane for failed-delivery and wrong-item tickets",
         "Urgent tickets sat open for 30+ hours in August because they were mixed with general queries.",
         "Hire two more agents; outsource Tier 1.", "Median time-to-resolve on urgent tickets under 24 hours."),
        (D(2026, 10, 6), 20, "Add festive-season temp agents for 5 Oct - 12 Nov",
         "Ticket volume rises sharply with Navratri and Diwali order peaks; response times slipped in the August backorder surge.",
         "Overtime only.", "First-response time under 4 hours throughout the festive period."),
    ]
    for (d0, own, title, rat, alts, exp) in cx_dec:
        t0 = di(d0)
        tk = sum(1 for x in R["tix"] if d0 < x["ts"].date() <= d0 + dt.timedelta(days=28))
        tkb = sum(1 for x in R["tix"] if d0 - dt.timedelta(days=28) < x["ts"].date() <= d0)
        st = "positive" if tk <= tkb * 1.05 else "mixed"
        act = None if d0 + dt.timedelta(days=28) > as_of else f"Tickets in the 4 weeks after: {tk} vs {tkb} in the 4 weeks before ({(tk / max(1, tkb) - 1) * 100:+.0f}%)."
        bk.dec(d0, "Customer Experience", own, title, rat, alts, [], exp, act, st if act else "pending", (d0 + dt.timedelta(days=30)) if act else None)
        bk.commit(bk.decs[-1], title.split(" to ")[0] + " - rollout checklist signed off", d0 + dt.timedelta(days=10), own)
    ops_dec = [
        (D(2026, 6, 3), "Operations", 12, "Introduce a Sunday half-shift at the Bhiwandi fulfilment centre",
         "Sunday dispatch capacity is 90 orders against ~115 orders/day of demand, so Monday starts with a dock backlog. A half shift with 6 packers covers it.",
         "Hire permanent weekend staff; accept Monday backlog.", "Dock backlog at Monday 9 am under 40 orders."),
        (D(2026, 7, 29), "Operations", 14, "Cut dispatch cut-off from 4 pm to 2 pm to protect next-day pickup",
         "Orders placed after 2 pm were missing carrier pickup and showing as late by day two.",
         "Add a second carrier pickup; keep 4 pm.", "Reduce same-day-slip orders by 30%."),
        (D(2026, 9, 29), "Operations", 12, "Hire 18 temp packers for the 5 Oct - 12 Nov festive peak",
         "Dock capacity is ~190 orders/day; the Navratri-Diwali forecast peaks above 250 orders/day. Without temps the dock backlog and late deliveries would repeat the August pattern.",
         "Overtime plus a second shift; outsource to a 3PL.", "Dock backlog under 100 orders on any day; late-delivery rate under 12%."),
        (D(2026, 10, 14), "Operations", 13, "Switch to carrier-assigned promised dates for remote pin codes",
         "Remote-zone shipments (7-day SLA) miss promises most often; widening the promise by one day for those zones is cheaper than complaints.",
         "Keep the current promise; subsidise express shipping.", "Late rate on remote zones under 12%."),
    ]
    for (d0, dept, own, title, rat, alts, exp) in ops_dec:
        t0 = di(d0)
        wb = week_metrics(A, t0 - 14, t0 - 1)
        wa = week_metrics(A, t0 + 7, t0 + 28)
        st = "pending" if d0 + dt.timedelta(days=28) > as_of else ("positive" if wa["late_rate"] <= wb["late_rate"] else "mixed")
        act = None if st == "pending" else f"Late-delivery rate {wb['late_rate']:.1f}% in the two weeks before vs {wa['late_rate']:.1f}% in the 3 weeks starting a week after; dock backlog averaged {wa['dock']} orders at the end of the window."
        bk.dec(d0, dept, own, title, rat, alts, [], exp, act, st, (d0 + dt.timedelta(days=35)) if act else None)
        bk.commit(bk.decs[-1], title.split(" to ")[0] + " - implementation confirmed", d0 + dt.timedelta(days=7), own)
        bk.commit(bk.decs[-1], "Fulfilment Supervisor to report the impact in the weekly ops review", d0 + dt.timedelta(days=35), 14)
    merch_dec = [
        (D(2026, 6, 17), 4, "Increase list price of silk sarees by 5% from 1 July",
         "Bhagalpur and Varanasi both raised mulberry silk costs by 6-8%; silk saree gross margin would otherwise fall ~3 points. Price tests at a comparable brand showed low elasticity above INR 4,000.",
         "Absorb the increase; reduce zari content.", "Hold silk saree units within 5% of run-rate."),
        (D(2026, 7, 22), 6, "Launch a 12-piece Diwali Ethnic Edit capsule in early October",
         "Ethnic Sets and Kurtas more than double over Navratri-Diwali; a capsule adds newness without cannibalising the core range. Sampling lead of 3-4 weeks fits an October launch.",
         "Extend the core range instead; delay to 2027.", "Capsule contributes 8% of festive ethnic revenue."),
        (D(2026, 8, 12), 5, "Delist ten slow-moving shirts and trousers (fewer than 6 units in 90 days)",
         "Ten SKUs hold about 1,100 units and sell fewer than 6 units a quarter; keeping them dilutes buying focus and storage.",
         "Run clearance promotion first; hold for winter.", "Release INR 6-8 lakh of working capital."),
        (D(2026, 9, 9), 4, "Pre-buy 20% extra cover on Navratri and Diwali ethnic SKUs",
         "Last year's festive demand outran stock on the top 15 ethnic SKUs. A 20% pre-buy costs ~INR 14 lakh in working capital but protects peak revenue.",
         "Pre-buy 10%; wait for September sell-through.", "No more than 5 top ethnic SKUs stock out in the festive window."),
        (D(2026, 10, 1), 7, "Freeze new SKU launches from 10 Oct to 15 Nov",
         "Launches during the festive peak pull merchandising and photography time from replenishment and stock-checking.",
         "Launch selectively; keep calendar.", "No unplanned stockouts due to launch workload."),
    ]
    for (d0, own, title, rat, alts, exp) in merch_dec:
        done = d0 + dt.timedelta(days=45) <= as_of
        st = "pending" if not done else str(rng.choice(["positive", "positive", "mixed"]))
        act = None
        if done:
            act = {"positive": "Landed within the expected range on review.", "mixed": "Partly met the objective; review in the next planning cycle."}[st]
        bk.dec(d0, "Merchandising", own, title, rat, alts, [], exp, act, st, (d0 + dt.timedelta(days=50)) if done else None)
        bk.commit(bk.decs[-1], title.split(" from ")[0].split(" in ")[0] + " - Category Planner to publish the revised plan", d0 + dt.timedelta(days=10), 7)
    fin_dec = [
        (D(2026, 6, 24), 3, "Finance", "Approve INR 25 lakh working-capital line for festive inventory pre-buy",
         "Peak-season inventory will outrun operating cash from September; a short-term line at 10.5% is cheaper than losing festive sales.",
         "Use equity bridge; delay buy.", "Line drawn only in Sep-Nov and repaid by 15 Dec."),
        (D(2026, 8, 19), 22, "Finance", "Cap promotional discount at 12% of gross revenue per month",
         f"Promo discounts reached {inr(float(R['disc'][:, di(D(2026, 7, 1)):di(D(2026, 8, 1))].sum()))} in July. Without a cap, margin dilution compounds with COGS inflation.",
         "Case-by-case approvals; category-level caps.", "Blended gross margin above 50%."),
        (D(2026, 10, 7), 23, "Finance", "Move to weekly cash-flow forecasting through Diwali",
         "Supplier payments, festive pre-buys and refunds create swings that a monthly view hides.", "Keep monthly forecast.", "No overdraft usage during festive peak."),
    ]
    for (d0, own, dept, title, rat, alts, exp) in fin_dec:
        done = d0 + dt.timedelta(days=45) <= as_of
        st = "pending" if not done else str(rng.choice(["positive", "mixed"]))
        bk.dec(d0, dept, own, title, rat, alts, [], exp, ("Reviewed at the monthly finance review; broadly on track." if done and st == "positive" else ("Partly effective; revisit in Q3 close." if done else None)),
               st, (d0 + dt.timedelta(days=50)) if done else None)
        bk.commit(bk.decs[-1], title + " - controller sign-off", d0 + dt.timedelta(days=14), 22)
    return bk


def finalize_book(bk: Book, A):
    """Assign ids and produce meeting/decision/commitment/memory rows."""
    W, R = A.W, A.R
    rng = np.random.default_rng([W["seed"], 5150])
    as_of, days, start, T = W["as_of"], W["days"], W["start"], W["T"]
    cutoff = R["cutoff"]
    # series meeting summaries
    for m in bk.meet:
        if m["series"]:
            m["summary"] = series_summary(bk, m)
    bk.meet.sort(key=lambda m: (m["t"], m["title"]))
    for i, m in enumerate(bk.meet, 1):
        m["id"] = i
        m["source_ref"] = f"minutes/{m['t']:%Y-%m-%d}-{''.join(c if c.isalnum() else '-' for c in m['title'].lower())[:40].strip('-')}"
    by_key = {m["key"]: m for m in bk.meet if m["key"]}
    series_by_dept = defaultdict(list)
    for m in bk.meet:
        if m["series"]:
            for d_ in m["depts"]:
                series_by_dept[d_].append(m)
    slot = defaultdict(int)
    for dc in bk.decs:
        m = None
        if dc["mkey"]:
            m = by_key[dc["mkey"]]
        elif not dc["pre"]:
            cands = series_by_dept.get(dc["dept"], [])
            if cands:
                m = min(cands, key=lambda x: abs((x["t"].date() - dc["date"]).days))
                if abs((m["t"].date() - dc["date"]).days) > 9:
                    m = None
        if m is not None:
            slot[m["id"]] += 1
            dc["t"] = m["t"] + dt.timedelta(minutes=20 * slot[m["id"]])
            dc["meeting"] = m
            m["decs"].append(dc)
        else:
            dc["t"] = dt.datetime(dc["date"].year, dc["date"].month, dc["date"].day, 15, int(rng.integers(0, 50)), tzinfo=IST)
            dc["meeting"] = None
        if dc["t"] > cutoff:
            dc["t"] = cutoff - dt.timedelta(hours=2)
    # series meeting text: add decisions
    for m in bk.meet:
        if m["series"] and m["decs"]:
            m["summary"] += " Decisions: " + "; ".join(d["title"] for d in m["decs"]) + "."
    bk.decs.sort(key=lambda d: (d["t"], d["title"]))
    for i, d in enumerate(bk.decs, 1):
        d["id"] = i
    # commitments
    for dc in bk.decs:
        for c in dc["commits"]:
            c["dec"] = dc
            c["made"] = c.get("made") or dc["t"]
    comms = [c for dc in bk.decs for c in dc["commits"]]
    for c in comms:
        c["owner"] = c["owner"] or dc_owner(c["dec"], rng)
        due = c["due"]
        if due < c["made"].date():
            due = c["made"].date() + dt.timedelta(days=3)
            c["due"] = due
        if c["status"] is None:
            if due > as_of:
                c["status"], c["resolved"] = "open", None
            else:
                u = rng.random()
                if u < 0.74:
                    c["status"] = "done"
                    c["resolved"] = max(c["made"].date(), due - dt.timedelta(days=int(rng.integers(0, 5))))
                elif u < 0.88:
                    c["status"] = "missed"
                    c["resolved"] = min(as_of, due + dt.timedelta(days=int(rng.integers(1, 6))))
                else:
                    c["status"], c["resolved"] = "open", None
        if c["status"] == "open" and due <= as_of:
            pass
        c["res_t"] = None
        if c["resolved"]:
            c["res_t"] = dt.datetime(c["resolved"].year, c["resolved"].month, c["resolved"].day, 17, 0, tzinfo=IST)
            if c["res_t"] < c["made"]:
                c["res_t"] = c["made"] + dt.timedelta(hours=4)
            if c["res_t"] > cutoff:
                c["res_t"] = cutoff
    comms.sort(key=lambda c: (c["made"], c["desc"]))
    for i, c in enumerate(comms, 1):
        c["id"] = i
    meet_rows = []
    for m in bk.meet:
        summ = m["summary"]
        if not m["series"] and m["decs"]:
            summ += " Decision(s) recorded: " + "; ".join(d["title"] for d in m["decs"]) + "."
        m["summary"] = summ
        meet_rows.append((m["id"], m["t"], m["title"], m["dept"], m["att"], summ, m["source_ref"]))
    dec_rows = []
    for d in bk.decs:
        outd = None
        if d["status"] != "pending":
            od = d["out_d"] or (d["date"] + dt.timedelta(days=30))
            od = min(od, as_of)
            outd = max(dt.datetime(od.year, od.month, od.day, 12, 0, tzinfo=IST), d["t"] + dt.timedelta(days=1))
            if outd > cutoff:
                outd = cutoff
        d["out_t"] = outd
        dec_rows.append((d["id"], d["t"], d["title"], d["dept"], d["owner"], d["meeting"]["id"] if d["meeting"] else None, d["rationale"], d["alts"],
                         json.dumps(d["ents"]), d["expected"], d["actual"], d["status"], outd, f"decision-log/DEC-{d['id']:04d}"))
    com_rows = []
    for c in comms:
        d = c["dec"]
        mid = by_key[c["mkey"]]["id"] if c.get("mkey") else (d["meeting"]["id"] if d["meeting"] else None)
        c["meeting_id"] = mid
        com_rows.append((c["id"], c["made"], c["owner"], EMP[c["owner"]][3], c["desc"], c["due"], c["status"], c["res_t"], d["id"], mid,
                         json.dumps(c["ents"] or d["ents"][:2])))
    return meet_rows, dec_rows, com_rows, comms


def dc_owner(dc, rng):
    return dc["owner"]

def emp_e(i):
    return ent("employee", i, EMP[i][1])


def build_memory(bk: Book, A, comms):
    W, R, S = A.W, A.R, A.S
    prods, days, T, as_of = W["prods"], W["days"], W["T"], W["as_of"]
    cutoff = R["cutoff"]
    items = []

    def add(id_, kind, ts, dept, title, desc, ents, evid, outcome, st, sid_):
        if ts > cutoff:
            ts = cutoff
        items.append((id_, kind, ts, dept, title, desc, json.dumps(ents), json.dumps(evid), outcome, st, str(sid_)))

    for m in bk.meet:
        ents = [emp_e(i) for i in m["att"][:5]]
        for d in m["decs"]:
            ents += d["ents"][:2]
        add(f"meeting:{m['id']}", "meeting", m["t"], m["dept"], m["title"], m["summary"], ents, [], None, "meetings", m["id"])
    for d in bk.decs:
        desc = d["rationale"]
        if d["alts"]:
            desc += " Alternatives considered: " + d["alts"]
        if d["expected"]:
            desc += " Expected outcome: " + d["expected"]
        out = f"[{d['status']}] {d['actual']}" if d["actual"] else (f"[{d['status']}] Outcome not yet known." if d["status"] == "pending" else f"[{d['status']}]")
        add(f"decision:{d['id']}", "decision", d["t"], d["dept"], d["title"], desc, d["ents"] + [emp_e(d["owner"])], d["evidence"], out, "decisions", d["id"])
    for c in comms:
        kind = "supplier_commitment" if c["supplier"] else "commitment"
        if c["status"] == "done":
            out = f"Done on {c['resolved']:%d %b %Y}."
        elif c["status"] == "missed":
            out = f"Missed (due {c['due']:%d %b %Y})."
        else:
            od = (as_of - c["due"]).days
            out = f"Open; {od} days overdue." if od > 0 else f"Open; due {c['due']:%d %b %Y}."
        if c["outcome"]:
            out = c["outcome"]
        desc = f"{c['desc']} Owner: {EMP[c['owner']][1]} ({EMP[c['owner']][2]}). Due {c['due']:%d %b %Y}."
        add(f"{kind}:{c['id']}", kind, c["made"], c["dec"]["dept"] if not c["supplier"] else "Supply Chain", c["desc"][:140], desc,
            (c["ents"] or c["dec"]["ents"][:2]) + [emp_e(c["owner"])], c["evidence"], out, "commitments", c["id"])
    # ---- events ----
    ne = 0
    sto = sorted(A.eps, key=lambda e: -(prods[e["p"]].rate * e["n"]))[:24]
    for ep in sorted(sto, key=lambda e: e["ts"]):
        p = prods[ep["p"]]
        s_ = SUP[p.sup]
        ongoing = ep["te"] >= T - 1
        back = int(S["back_units_day"][ep["p"], ep["ts"]:ep["te"] + 1].max())
        add(f"event:stockout-{p.id}-{ep['ts']}", "event", day_ts(W["start"], ep["ts"], 9 * 3600), "Supply Chain", f"Stockout: {p.name} ({p.sku})",
            f"{p.name} fell to zero availability on {A.ds(ep['ts'])}. Peak backorder {back} units. Supplier: {s_[2]} ({s_[3]}). "
            f"Typical demand ~{p.rate_u:.1f} units/day.", [ent("product", p.id, p.name), ent("supplier", s_[0], s_[2])],
            [evd("inventory_snapshots", f"{p.id}:{days[ep['ts']]}", f"{p.sku} availability 0 from {A.ds(ep['ts'])}")],
            "Ongoing at simulation date." if ongoing else f"Lasted {ep['n']} days, ended {A.ds(ep['te'])}.", "inventory_snapshots", f"{p.id}:{days[ep['ts']]}")
    late = sorted([(R["pdelay"].get(r[0], 0), r[0]) for r in R["pos"] if r[9] == "received" and R["pdelay"].get(r[0], 0) >= 10], reverse=True)[:18]
    for dly, pid in sorted(late, key=lambda x: x[1]):
        r = R["pos"][pid - 1]
        s_ = SUP[r[2]]
        p = prods[r[3] - 1]
        add(f"event:po-delay-{pid}", "event", dt.datetime(r[7].year, r[7].month, r[7].day, 10, 0, tzinfo=IST) + dt.timedelta(days=3), "Supply Chain",
            f"Supplier delay: PO-{pid:04d} from {s_[2]}", f"PO-{pid:04d} for {r[4]} units of {p.name} was promised {r[7]:%d %b} and was received {dly} days late ({r[8]:%d %b}). {r[10] or ''}",
            [ent("supplier", s_[0], s_[2]), ent("product", p.id, p.name)], [po_label(A, pid)], f"Received {dly} days late.", "purchase_orders", pid)
    # failure spikes by week
    wk = defaultdict(lambda: [0, 0])
    for x in R["ship_info"]:
        if x["sh"] and x["sh"]["att"] <= T - 1:
            w = x["sh"]["att"] // 7
            wk[w][0] += 1
            wk[w][1] += 1 if x["sh"]["failed1"] else 0
    tot = sum(v[1] for v in wk.values()) / max(1, sum(v[0] for v in wk.values()))
    spikes = sorted([(v[1] / v[0], w) for w, v in wk.items() if v[0] >= 80 and v[1] / v[0] > tot * 1.35], reverse=True)[:4]
    for rate, w in sorted(spikes, key=lambda x: x[1]):
        add(f"event:fail-spike-w{w}", "event", day_ts(W["start"], min(T - 1, w * 7 + 6), 18 * 3600), "Operations", "Delivery-failure spike",
            f"First-attempt delivery failure reached {rate * 100:.1f}% in the week starting {days[w * 7]:%d %b} versus a {tot * 100:.1f}% average across the period ({wk[w][1]} of {wk[w][0]} shipments).",
            [ent("department", 0, "Operations")], [evd("shipments", 0, f"{wk[w][1]} failed first attempts in week of {days[w * 7]:%d %b}")],
            "Carrier mix reviewed." if days[w * 7] > D(2026, 10, 1) else None, "shipments", f"week-{w}")
    dl = S["dock_len"]
    t = 0
    cnt = 0
    while t < T and cnt < 3:
        if dl[t] >= 100:
            e = t
            while e + 1 < T and dl[e + 1] >= 100:
                e += 1
            add(f"event:dock-{t}", "event", day_ts(W["start"], t, 18 * 3600), "Operations", "Dispatch backlog at the fulfilment centre",
                f"Orders waiting for dispatch peaked at {max(dl[t:e + 1])} between {A.ds(t)} and {A.ds(e)}; capacity is ~190 orders/day (90 on Sundays).",
                [ent("department", 0, "Operations")], [], f"Cleared after {e - t + 1} days.", "orders", f"dock-{t}")
            cnt += 1
            t = e + 1
        else:
            t += 1
    for k, st in A.pstats.items():
        if st["verdict"] in ("positive", "negative") and PROMOS[k][2] < as_of:
            nm = PROMOS[k][0]
            add(f"event:promo-{k + 1}", "event", day_ts(W["start"], min(T - 1, st["t1"] + 1), 10 * 3600), "Marketing", f"Promotion result: {nm}",
                f"{nm} ran {PROMOS[k][1]:%d %b}-{PROMOS[k][2]:%d %b} at {PROMOS[k][3]:.0f}% off: units/day {st['uplift']:+.0f}% vs the prior two weeks, margin {st['margin']:.1f}% vs {st['margin_pre']:.1f}%.",
                [ent("promotion", k + 1, nm)], [evd("promotions", k + 1, nm)], "Success" if st["verdict"] == "positive" else "Unsuccessful", "promotions", k + 1)
    hero = A.hero
    d28 = float(R["units"][A.hp, T - 28:].sum() / 28)
    av = int(R["AV"][A.hp, T - 1])
    hpo = [po for po in S["pos"] if po["p"] == A.hp and po["recv_t"] > T - 1 and not po["cancelled"]]
    add("event:hero-risk-now", "event", day_ts(W["start"], T - 1, 9 * 3600), "Supply Chain", f"Inventory risk: {hero.name} cover {av / d28:.1f} days",
        f"{hero.name} ({hero.sku}) has {av} units available against ~{d28:.1f} units/day recent demand. "
        + (f"The only open PO (PO-{hpo[0]['id']:04d}, Kaveri Weaves) is promised {hpo[0]['promised']:%d %b}, and Kaveri's recent POs have averaged well over their promised lead." if hpo else "No open PO."),
        [ent("product", hero.id, hero.name), ent("supplier", KAVERI, "Kaveri Weaves")],
        [evd("inventory_snapshots", f"{hero.id}:{days[T - 1]}", f"{av} units available"), po_label(A, hpo[0]["id"])] if hpo else [], "At risk.", "inventory_snapshots", f"{hero.id}:{days[T - 1]}")
    # ---- escalations ----
    esc = [x for x in R["tix"] if x["status"] == "escalated" or x["prio"] == "urgent"]
    step = max(1, len(esc) // 55)
    for x in esc[::step]:
        add(f"escalation:{x['id']}", "escalation", x["ts"], "Customer Experience", f"Escalated ticket T-{x['id']}: {x['cat'].replace('_', ' ')}",
            f"{x['summary']} Priority {x['prio']}, status {x['status']}.", [ent("customer", x["cust"] + 1, W["cust"][x["cust"]][2])],
            [evd("support_tickets", x["id"], f"Ticket {x['id']} on order {x['o'].no}")], f"Ticket {x['status']}.", "support_tickets", x["id"])
    # ---- objectives ----
    def late_rate(d0, d1):
        v = [x for x in R["ship_info"] if x["status"] == "delivered" and d0 <= days[x["deliv_t"]] <= d1]
        return (sum(1 for x in v if x["late_days"] > 0) / len(v) * 100) if v else 0.0
    def margin(d0, d1):
        a, b = A.di(d0), A.di(d1)
        rv = float(R["rev"][:, a:b + 1].sum())
        return float(R["gp"][:, a:b + 1].sum()) / rv * 100 if rv else 0.0
    q1_late = late_rate(D(2026, 5, 15), D(2026, 6, 30))
    q1_m = margin(D(2026, 5, 15), D(2026, 6, 30))
    r1 = float(R["day_rev"][A.di(D(2026, 5, 15)):A.di(D(2026, 6, 30)) + 1].sum()) / 47
    r2 = float(R["day_rev"][A.di(D(2026, 7, 1)):A.di(D(2026, 9, 30)) + 1].sum()) / 92
    sod = lambda a, b: int(sum(min(e["te"], b) - max(e["ts"], a) + 1 for e in A.eps if e["ts"] <= b and e["te"] >= a))
    so1 = sod(A.di(D(2026, 5, 15)), A.di(D(2026, 6, 30))) / 47
    so2 = sod(A.di(D(2026, 7, 1)), A.di(D(2026, 9, 30))) / 92
    objs = [
        (D(2026, 4, 1), "Q1 FY27", 2, "Keep on-time delivery above 90% in Q1", "Fulfilment promise kept on at least 90% of deliveries.",
         f"Measured from 15 May: {100 - q1_late:.1f}% on time ({'met' if q1_late <= 10 else 'missed'})."),
        (D(2026, 4, 1), "Q1 FY27", 3, "Hold gross margin above 52% after discounts", "Protect margin while running at most five promotions.",
         f"Measured from 15 May: {q1_m:.1f}% ({'met' if q1_m >= 52 else 'missed'})."),
        (D(2026, 4, 1), "Q1 FY27", 19, "Keep return rate under 8% of delivered items", "Fit guidance and QC to bring returns down.", None),
        (D(2026, 7, 1), "Q2 FY27", 1, "Grow daily net revenue 12% over Q1", "Driven by Raksha Bandhan, Onam and range depth in ethnic wear.",
         f"Average daily net revenue {inr(r2)} vs {inr(r1)} in the earlier window ({(r2 / r1 - 1) * 100:+.0f}%)."),
        (D(2026, 7, 1), "Q2 FY27", 8, "Cut stockout SKU-days by 25%", "Better reorder discipline and earlier PO placement.",
         f"Average SKUs at zero availability {so2:.1f}/day vs {so1:.1f}/day earlier ({(so2 / so1 - 1) * 100 if so1 else 0:+.0f}%)."),
        (D(2026, 7, 1), "Q2 FY27", 9, "Raise on-time rate to 90% for each of the top-8 suppliers", "Supplier scorecards and escalation path.",
         f"Not met: Kaveri Weaves on-time rate fell to {ontime(A, KAVERI, D(2026, 8, 1), D(2026, 9, 30))[0] / max(1, ontime(A, KAVERI, D(2026, 8, 1), D(2026, 9, 30))[1]) * 100:.0f}% in Aug-Sep."),
        (D(2026, 7, 1), "Q2 FY27", 15, "Run promotions that return at least 1.5x their discount in gross profit", "Stop low-ROI promotions.", None),
        (D(2026, 10, 1), "Q3 FY27", 2, "Sustain 90% on-time delivery through the Diwali peak", "Add temp packers and rebalance carriers.", None),
        (D(2026, 10, 1), "Q3 FY27", 8, "Dual-source the top 3 single-source SKU families", "Reduce supplier concentration risk, starting with linen.", None),
        (D(2026, 10, 1), "Q3 FY27", 3, "Release INR 10 lakh of working capital from excess stock", "Markdown and delist slow movers.", None),
        (D(2026, 10, 1), "Q3 FY27", 19, "First-response time under 4 hours on all tickets", "Festive temp agents and priority lanes.", None),
    ]
    for i, (d0, q, own, title, desc, outc) in enumerate(objs, 1):
        add(f"objective:{i}", "objective", dt.datetime(d0.year, d0.month, d0.day, 10, 0, tzinfo=IST), EMP[own][3], f"{q} objective: {title}", f"{desc} Owner: {EMP[own][1]}.",
            [emp_e(own)], [], outc, "objectives", f"{q}-O{i}")
    seen = set()
    out = []
    for it in items:
        if it[0] in seen:
            continue
        seen.add(it[0])
        out.append(it)
    return out


# ───────────────────────── loading ─────────────────────────
TABLE_COLS = {
    "employees": "id,name,title,department,email",
    "suppliers": "id,code,name,city,state,speciality,base_lead_days,onboarded_on",
    "products": "id,sku,name,category,fabric,supplier_id,unit_cost,list_price,launched_on,reorder_point,reorder_qty,lifecycle",
    "customers": "id,code,name,city,state,segment,acquired_on,channel",
    "promotions": "id,code,name,starts_on,ends_on,discount_pct,scope_category,owner_id,rationale,outcome_summary",
    "orders": "id,order_no,customer_id,placed_at,channel,status,promotion_id,gross_amount,discount_amount,net_amount,ship_city,ship_state",
    "order_items": "id,order_id,product_id,qty,unit_price,unit_cost,discount,line_total",
    "inventory_snapshots": "snapshot_date,product_id,on_hand,reserved,available,inbound",
    "inventory_movements": "id,product_id,moved_at,kind,qty,reference",
    "purchase_orders": "id,po_no,supplier_id,product_id,qty,unit_cost,ordered_on,promised_on,received_on,status,notes",
    "shipments": "id,order_id,carrier,shipped_at,promised_by,delivered_at,status",
    "shipment_events": "id,shipment_id,event_at,event_type,location,note",
    "returns": "id,order_id,order_item_id,product_id,requested_at,reason,status,refund_amount,refunded_at",
    "support_tickets": "id,customer_id,order_id,opened_at,channel,category,priority,status,resolved_at,summary",
    "meetings": "id,held_at,title,department,attendees,summary,source_ref",
    "decisions": "id,decided_at,title,department,owner_id,meeting_id,rationale,alternatives,entities,expected_outcome,actual_outcome,outcome_status,outcome_recorded_at,source_ref",
    "commitments": "id,made_at,owner_id,department,description,due_on,status,resolved_at,decision_id,meeting_id,entities",
    "memory_items": "id,kind,occurred_at,department,title,description,entities,evidence,outcome,source_table,source_id",
}
LOAD_ORDER = ["suppliers", "products", "customers", "promotions", "orders", "order_items", "inventory_snapshots", "inventory_movements",
              "purchase_orders", "shipments", "shipment_events", "returns", "support_tickets", "meetings", "decisions", "commitments", "memory_items"]
RESET_ORDER = ["memory_items", "commitments", "decisions", "meetings", "support_tickets", "returns", "shipment_events", "shipments",
               "inventory_movements", "inventory_snapshots", "purchase_orders", "order_items", "orders", "promotions", "customers", "products", "suppliers"]
SETTING_KEYS = ["org_name", "org_tagline", "sim_start", "sim_as_of", "synthetic_banner", "generator_seed", "generator_version"]


def generate_all(seed, start, as_of, hero_init=HERO_INIT_STOCK, log=print):
    t0 = time.time()
    W, GO, S, pp, pi, lam, counts = build_sim(seed, start, as_of, hero_init)
    log(f"simulated {len(S['orders']):,} orders in {time.time() - t0:.1f}s")
    R = assemble(W, GO, S, pp, pi)
    gen_tickets(W, GO, S, R)
    A = analyze(W, GO, S, R)
    R["promotions"] = promo_rows(A)
    bk = build_narrative(A)
    meet_rows, dec_rows, com_rows, comms = finalize_book(bk, A)
    R["meetings"], R["decisions"], R["commitments"] = meet_rows, dec_rows, com_rows
    R["memory_items"] = build_memory(bk, A, comms)
    R["employees"] = [(e[0], e[1], e[2], e[3], f"{e[1].lower().split()[0]}.{e[1].lower().split()[-1]}@saanjhthreads.example") for e in EMPLOYEES]
    R["order_items"] = R["items"]
    R["inventory_snapshots"] = R["snaps"]
    R["inventory_movements"] = R["movements"]
    R["purchase_orders"] = R["pos"]
    R["shipments"] = R["ships"]
    R["shipment_events"] = R["events"]
    R["support_tickets"] = R["tickets"]
    R["settings"] = [("org_name", ORG_NAME), ("org_tagline", ORG_TAGLINE), ("sim_start", start.isoformat()), ("sim_as_of", as_of.isoformat()),
                     ("synthetic_banner", BANNER), ("generator_seed", str(seed)), ("generator_version", GENERATOR_VERSION)]
    log(f"generated all rows in {time.time() - t0:.1f}s")
    return W, A, R


def load(R, url, reset, log=print):
    import psycopg
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            if reset:
                for tb in RESET_ORDER:
                    cur.execute(f"DELETE FROM ss.{tb}")
                cur.execute("DELETE FROM ss.org_settings WHERE key = ANY(%s)", (SETTING_KEYS,))
                cur.execute("SAVEPOINT emp")
                try:
                    cur.execute("DELETE FROM ss.employees")
                    cur.execute("RELEASE SAVEPOINT emp")
                except psycopg.Error:
                    cur.execute("ROLLBACK TO SAVEPOINT emp")
            cur.execute("DELETE FROM ss.org_settings WHERE key = ANY(%s)", (SETTING_KEYS,))
            for k, v in R["settings"]:
                cur.execute("INSERT INTO ss.org_settings(key,value) VALUES (%s,%s)", (k, v))
            for e in R["employees"]:
                cur.execute("INSERT INTO ss.employees(id,name,title,department,email) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", e)
            for tb in LOAD_ORDER:
                rows = R[tb]
                cols = TABLE_COLS[tb]
                sql = f"INSERT INTO ss.{tb} ({cols}) VALUES ({','.join(['%s'] * (cols.count(',') + 1))})"
                # Row-level security on the ss tables rejects COPY FROM, so we use pipelined multi-row inserts.
                for i in range(0, len(rows), 5000):
                    cur.executemany(sql, rows[i:i + 5000])
                log(f"  {tb}: {len(rows):,}")
        conn.commit()


def main(argv=None):
    ap = argparse.ArgumentParser(description="SecondSeat synthetic data generator (all data is fictional).")
    ap.add_argument("--database-url", default=os.environ.get("SEED_DATABASE_URL"))
    ap.add_argument("--seed", type=int, default=20261110)
    ap.add_argument("--start", default="2026-05-15")
    ap.add_argument("--as-of", default="2026-11-10")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="generate but do not touch the database")
    ap.add_argument("--hero-init", type=int, default=HERO_INIT_STOCK)
    a = ap.parse_args(argv)
    start, as_of = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.as_of)
    t0 = time.time()
    W, A, R = generate_all(a.seed, start, as_of, a.hero_init)
    if a.dry_run or not a.database_url:
        if not a.dry_run:
            print("no --database-url / SEED_DATABASE_URL given; dry run only")
        for tb in LOAD_ORDER:
            print(f"  {tb}: {len(R[tb]):,}")
        return R, A
    load(R, a.database_url, a.reset)
    print(f"done in {time.time() - t0:.1f}s")
    return R, A


if __name__ == "__main__":
    main()
