"""Matching pipeline and break classification. Pure logic, no HTTP."""
import re
from datetime import date, datetime, timedelta, timezone

from rapidfuzz import fuzz

DATE_WINDOW_DAYS = 2
TOLERANCE_CENTS = 5
FUZZY_MIN = 90
ESCALATION_CENTS = 500_000

NOW = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm_ref(ref):
    return re.sub(r"[^a-z0-9]", "", (ref or "").lower())


def _gap(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def rule_exact(debits, credits):
    index = {(c["amount_cents"], c["value_date"], c["txn_ref"]): c for c in credits}
    for d in debits:
        c = index.get((d["amount_cents"], d["value_date"], d["txn_ref"]))
        if c:
            yield d, c


def rule_ref_norm(debits, credits):
    index = {(c["amount_cents"], c["value_date"], _norm_ref(c["txn_ref"])): c for c in credits}
    for d in debits:
        c = index.get((d["amount_cents"], d["value_date"], _norm_ref(d["txn_ref"])))
        if c and c["txn_ref"] != d["txn_ref"]:
            yield d, c


def rule_tolerance(debits, credits):
    for d in debits:
        for c in credits:
            if (abs(d["amount_cents"] - c["amount_cents"]) <= TOLERANCE_CENTS
                    and d["value_date"] == c["value_date"]
                    and fuzz.ratio(_norm_ref(d["txn_ref"]), _norm_ref(c["txn_ref"])) >= FUZZY_MIN):
                yield d, c
                break


def rule_date_window(debits, credits):
    for d in debits:
        for c in credits:
            if (d["amount_cents"] == c["amount_cents"]
                    and _gap(d["value_date"], c["value_date"]) <= DATE_WINDOW_DAYS
                    and (d["counterparty"] or "").strip()
                    and (d["counterparty"] or "").lower() == (c["counterparty"] or "").lower()):
                yield d, c
                break


RULES = [
    ("EXACT", 100, rule_exact),
    ("REF_NORM", 95, rule_ref_norm),
    ("TOLERANCE", 85, rule_tolerance),
    ("DATE_WINDOW", 75, rule_date_window),
]


def _severity(cents):
    if cents >= ESCALATION_CENTS:
        return "high", 8
    if cents >= 50_000:
        return "medium", 24
    return "low", 120


def _classify(item, batch, all_items, opposite_left):
    twins = [o for o in all_items
             if o["id"] != item["id"]
             and o["txn_ref"] == item["txn_ref"]
             and o["amount_cents"] == item["amount_cents"]
             and o["value_date"] == item["value_date"]]
    if twins:
        return "duplicate"
    if item["value_date"] > batch["cutoff"]:
        return "cutoff_violation"
    if not (item["counterparty"] or "").strip():
        return "missing_counterparty"
    if any(abs(o["amount_cents"] - item["amount_cents"]) <= TOLERANCE_CENTS for o in opposite_left):
        return "rounding"
    return "orphan_debit" if item["side"] == "debit" else "orphan_credit"


def reconcile(conn, batch_id, actor="system"):
    batch = conn.execute("SELECT * FROM batches WHERE id=?", (batch_id,)).fetchone()
    if batch is None:
        raise LookupError(f"batch {batch_id} not found")
    if batch["status"] not in ("validated", "processing"):
        raise ValueError(f"batch {batch_id} is {batch['status']}, cannot reconcile")

    conn.execute("UPDATE batches SET status='processing' WHERE id=?", (batch_id,))
    rows = conn.execute("SELECT * FROM items WHERE batch_id=?", (batch_id,)).fetchall()
    debits = [dict(r) for r in rows if r["side"] == "debit"]
    credits = [dict(r) for r in rows if r["side"] == "credit"]
    all_items = debits + credits

    used_d, used_c = set(), set()
    matched = 0

    def record(d, c, rule, score):
        nonlocal matched
        used_d.add(d["id"])
        used_c.add(c["id"])
        conn.execute(
            "INSERT INTO matches (debit_item_id, credit_item_id, rule, score, matched_at, matched_by)"
            " VALUES (?,?,?,?,?,?)",
            (d["id"], c["id"], rule, score, NOW(), actor),
        )
        for i in (d["id"], c["id"]):
            conn.execute("UPDATE items SET status='matched' WHERE id=?", (i,))
        matched += 1

    for name, score, fn in RULES:
        for d, c in fn(debits, credits):
            if d["id"] in used_d or c["id"] in used_c:
                continue
            record(d, c, name, score)

    for c in credits:
        if c["id"] in used_c:
            continue
        pool = [d for d in debits
                if d["id"] not in used_d
                and d["counterparty"] == c["counterparty"]
                and d["value_date"] == c["value_date"]]
        done = False
        for i in range(len(pool)):
            for j in range(i + 1, len(pool)):
                if pool[i]["amount_cents"] + pool[j]["amount_cents"] == c["amount_cents"]:
                    record(pool[i], c, "SPLIT", 70)
                    record(pool[j], c, "SPLIT", 70)
                    done = True
                    break
            if done:
                break

    left_d = [d for d in debits if d["id"] not in used_d]
    left_c = [c for c in credits if c["id"] not in used_c]
    breaks = 0
    for item in left_d + left_c:
        opposite = left_c if item["side"] == "debit" else left_d
        kind = _classify(item, batch, all_items, opposite)
        severity, hours = _severity(item["amount_cents"])
        opened = datetime.now(timezone.utc)
        conn.execute(
            "INSERT INTO breaks (item_id, type, severity, opened_at, sla_due_at)"
            " VALUES (?,?,?,?,?)",
            (item["id"], kind, severity, opened.isoformat(timespec="seconds"),
             (opened + timedelta(hours=hours)).isoformat(timespec="seconds")),
        )
        conn.execute("UPDATE items SET status='break' WHERE id=?", (item["id"],))
        breaks += 1

    conn.execute("UPDATE batches SET status='complete' WHERE id=?", (batch_id,))
    conn.execute(
        "INSERT INTO events (entity, entity_id, actor, action, payload_json, created_at)"
        " VALUES (?,?,?,?,?,?)",
        ("batch", batch_id, actor, "reconciled",
         f'{{"matched":{matched},"breaks":{breaks}}}', NOW()),
    )
    conn.commit()
    return {"matched": matched, "breaks": breaks}
