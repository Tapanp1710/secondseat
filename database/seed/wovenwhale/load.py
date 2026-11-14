"""Loader for the WovenWhale (Simulated) dataset, with host and organisation guards."""
from __future__ import annotations

import csv
import hashlib
import json
import os
from urllib.parse import urlsplit

from . import config as C

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

TABLE_COLS = {
    "employees": "id,name,title,department,email",
    "suppliers": "id,code,name,city,state,speciality,base_lead_days,onboarded_on",
    "products": "id,sku,name,category,fabric,supplier_id,unit_cost,list_price,launched_on,reorder_point,reorder_qty,lifecycle,"
                "subcategory,audience,season,description,rating,review_count,status,lead_days,mrp",
    "product_variants": "id,product_id,variant_sku,size,colour,stock_on_hand,is_active",
    "customers": "id,code,name,city,state,segment,acquired_on,channel,email,loyalty_tier",
    "promotions": "id,code,name,starts_on,ends_on,discount_pct,scope_category,owner_id,rationale,outcome_summary",
    "marketing_campaigns": "id,code,name,channel,objective,audience,starts_on,ends_on,budget,owner_id,promotion_id,notes",
    "campaign_daily": "campaign_id,day,spend,impressions,clicks",
    "orders": "id,order_no,customer_id,placed_at,channel,status,promotion_id,gross_amount,discount_amount,net_amount,ship_city,ship_state,"
              "campaign_id,shipping_fee,payment_method",
    "order_items": "id,order_id,product_id,qty,unit_price,unit_cost,discount,line_total,variant_id",
    "inventory_snapshots": "snapshot_date,product_id,on_hand,reserved,available,inbound",
    "inventory_movements": "id,product_id,moved_at,kind,qty,reference",
    "purchase_orders": "id,po_no,supplier_id,product_id,qty,unit_cost,ordered_on,promised_on,received_on,status,notes",
    "shipments": "id,order_id,carrier,shipped_at,promised_by,delivered_at,status,cost,attempts,awb",
    "shipment_events": "id,shipment_id,event_at,event_type,location,note",
    "returns": "id,order_id,order_item_id,product_id,requested_at,reason,status,refund_amount,refunded_at",
    "payments": "id,order_id,occurred_at,kind,method,status,amount,gateway_fee,return_id,failure_reason,reference",
    "support_tickets": "id,customer_id,order_id,opened_at,channel,category,priority,status,resolved_at,summary,department,"
                       "assigned_employee_id,first_response_at,csat,root_cause,resolution_note,carrier",
    "web_events": "id,occurred_at,session_id,customer_id,event_type,page,product_id,campaign_id,order_id,device,site_release",
    "expenses": "id,incurred_on,category,department,vendor,amount,description",
    "meetings": "id,held_at,title,department,attendees,summary,source_ref",
    "decisions": "id,decided_at,title,department,owner_id,meeting_id,rationale,alternatives,entities,expected_outcome,actual_outcome,"
                 "outcome_status,outcome_recorded_at,source_ref,details",
    "commitments": "id,made_at,owner_id,department,description,due_on,status,resolved_at,decision_id,meeting_id,entities",
    "incidents": "id,opened_at,resolved_at,kind,severity,department,title,description,root_cause,impact,status,owner_id,entities,evidence",
    "discussions": "id,thread_id,posted_at,author_id,department,channel,subject,body,stance,entities,evidence,confidence,verification,"
                   "decision_id,meeting_id",
    "memory_items": "id,kind,occurred_at,department,title,description,entities,evidence,outcome,source_table,source_id",
}
LOAD_ORDER = ["suppliers", "products", "product_variants", "customers", "promotions", "marketing_campaigns", "campaign_daily", "orders",
              "order_items", "inventory_snapshots", "inventory_movements", "purchase_orders", "shipments", "shipment_events", "returns",
              "payments", "support_tickets", "web_events", "expenses", "meetings", "decisions", "commitments", "incidents", "discussions",
              "memory_items"]
RESET_ORDER = ["memory_items", "discussions", "incidents", "commitments", "decisions", "meetings", "expenses", "web_events", "support_tickets",
               "payments", "returns", "shipment_events", "shipments", "inventory_movements", "inventory_snapshots", "purchase_orders",
               "order_items", "orders", "campaign_daily", "marketing_campaigns", "promotions", "customers", "product_variants", "products",
               "suppliers"]
SETTING_KEYS = ["org_name", "org_tagline", "sim_start", "sim_as_of", "synthetic_banner", "generator_seed", "generator_version",
                "dataset_manifest", "web_events_sampling"]


class GuardError(RuntimeError):
    pass


def check_host(url: str, allow_remote_host: str | None) -> str:
    """Refuse any non-local host unless that exact hostname was explicitly allowed."""
    host = urlsplit(url).hostname
    if host is None:
        raise GuardError("database URL has no host")
    if host in LOCAL_HOSTS:
        return host
    if allow_remote_host and host == allow_remote_host:
        return host
    raise GuardError(f"refusing to write to non-local host {host!r}; pass --allow-remote-host {host} to confirm")


def check_org(existing_org: str | None, host: str) -> None:
    """Refuse to touch a database that holds another organisation (above all the Saanjh demo org)."""
    if existing_org is None:
        return
    if existing_org == C.SAANJH_NAME:
        raise GuardError(f"refusing: target database holds the organisation {existing_org!r}")
    if existing_org != C.ORG_NAME:
        raise GuardError(f"refusing: target database holds a different organisation ({existing_org!r})")


def manifest(R: dict) -> dict:
    out = {}
    for tb in ["employees"] + LOAD_ORDER:
        h = hashlib.sha256()
        for row in R[tb]:
            h.update(repr(row).encode("utf-8"))
            h.update(b"\n")
        out[tb] = {"rows": len(R[tb]), "sha256": h.hexdigest()}
    return out


def write_out_dir(R: dict, man: dict, out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, indent=2, sort_keys=True)
    with open(os.path.join(out_dir, "counts.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["table", "rows", "sha256"])
        for tb, v in man.items():
            w.writerow([tb, v["rows"], v["sha256"]])


def load(R: dict, url: str, reset: bool, allow_remote_host: str | None = None, log=print) -> None:
    import psycopg
    host = check_host(url, allow_remote_host)
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute("select value from ss.org_settings where key = 'org_name'")
            row = cur.fetchone()
            check_org(row[0] if row else None, host)
            if host not in LOCAL_HOSTS and row is None:
                cur.execute("select count(*) from ss.orders")
                if cur.fetchone()[0] > 0:
                    raise GuardError("refusing: remote database has operational rows but no org_name setting")
            cur.execute("select (select count(*) from ss.predictions) + (select count(*) from ss.prediction_evaluations)")
            ledger = cur.fetchone()[0]
            if reset:
                if ledger:
                    raise GuardError(f"refusing --reset: the append-only prediction ledger holds {ledger} rows. Wipe it deliberately on a local "
                                     "copy (scripts/replay_predictions.py --wipe-local-ledger --owner-url ...) or seed a fresh database.")
                for tb in RESET_ORDER:
                    cur.execute(f"DELETE FROM ss.{tb}")
                cur.execute("SAVEPOINT emp")
                try:
                    cur.execute("DELETE FROM ss.employees")
                    cur.execute("RELEASE SAVEPOINT emp")
                except psycopg.Error:
                    cur.execute("ROLLBACK TO SAVEPOINT emp")
            else:
                cur.execute("select count(*) from ss.orders")
                if cur.fetchone()[0]:
                    raise GuardError("target already holds orders; use --reset to replace the WovenWhale dataset")
            cur.execute("DELETE FROM ss.org_settings WHERE key = ANY(%s)", (SETTING_KEYS,))
            for k, v in R["settings"]:
                cur.execute("INSERT INTO ss.org_settings(key,value) VALUES (%s,%s)", (k, v))
            for e in R["employees"]:
                cur.execute("INSERT INTO ss.employees(id,name,title,department,email) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", e)
            for tb in LOAD_ORDER:
                rows = R[tb]
                cols = TABLE_COLS[tb]
                sql = f"INSERT INTO ss.{tb} ({cols}) VALUES ({','.join(['%s'] * (cols.count(',') + 1))})"
                # Row-level security on the ss tables rejects COPY FROM, so batched executemany is used.
                for i in range(0, len(rows), 5000):
                    cur.executemany(sql, rows[i:i + 5000])
                log(f"  {tb}: {len(rows):,}")
        conn.commit()
