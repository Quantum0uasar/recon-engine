"""Deterministic synthetic batch generator."""
import argparse
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import models  # noqa: E402

PARTIES = ["NORTHWIND SUPPLY", "ACME LOGISTICS", "PINNACLE PARTS", "HARBOUR FREIGHT",
           "MERIDIAN TOOLS", "CASCADE FOODS", "SUMMIT HARDWARE", "ORCHARD MEDICAL"]
CHANNELS = ["eft", "wire", "cheque", "internal"]


def build_batch(rng, idx, rows, error_rate, base_day):
    batch_ref = f"BATCH-{base_day:%Y%m%d}-{idx:03d}"
    cutoff = base_day.isoformat()
    items = []
    for _ in range(rows // 2):
        amount = rng.randrange(2_500, 900_000)
        party = rng.choice(PARTIES)
        ref = f"PMT-{rng.randrange(100000, 999999)}"
        day = base_day.isoformat()
        for side in ("debit", "credit"):
            items.append({"side": side, "amount_cents": amount, "counterparty": party,
                          "txn_ref": ref, "value_date": day,
                          "channel": rng.choice(CHANNELS),
                          "account_ref": f"AC{rng.randrange(10000, 99999)}"})
        if rng.random() < error_rate:
            kind = rng.choice(["dup", "amount", "date", "party", "orphan", "cutoff", "round"])
            victim = items[-1]
            if kind == "dup":
                items.append(dict(victim))
            elif kind == "amount":
                victim["amount_cents"] += rng.randrange(1, 400)
            elif kind == "date":
                victim["value_date"] = (base_day - timedelta(days=rng.randrange(4, 9))).isoformat()
            elif kind == "party":
                victim["counterparty"] = ""
                victim["txn_ref"] = f"PMT-{rng.randrange(100000, 999999)}"
            elif kind == "orphan":
                victim["txn_ref"] = f"PMT-{rng.randrange(100000, 999999)}"
            elif kind == "cutoff":
                victim["value_date"] = (base_day + timedelta(days=1)).isoformat()
                victim["counterparty"] = ""
            elif kind == "round":
                victim["amount_cents"] += rng.choice([1, 2, 3])
                victim["txn_ref"] = "PMT-" + victim["txn_ref"][-3:] + "9"
    control_count = len(items)
    control_total = sum(i["amount_cents"] for i in items)
    return batch_ref, cutoff, items, control_count, control_total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batches", type=int, default=12)
    ap.add_argument("--rows", type=int, default=200)
    ap.add_argument("--error-rate", type=float, default=0.05)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--db", default=str(models.DB_PATH))
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    if args.reset and Path(args.db).exists():
        Path(args.db).unlink()
    models.init_db(args.db)
    rng = random.Random(args.seed)
    base = date(2026, 12, 21)
    conn = models.connect(args.db)

    for idx in range(args.batches):
        day = base + timedelta(days=idx % 5)
        ref, cutoff, items, cc, ct = build_batch(rng, idx, args.rows, args.error_rate, day)
        broken_control = idx in (3, 7)
        cur = conn.execute(
            "INSERT INTO batches (batch_ref, source, value_date, cutoff, control_count,"
            " control_total_cents) VALUES (?,?,?,?,?,?)",
            (ref, rng.choice(["ledger", "statement"]), cutoff, cutoff,
             cc + (1 if broken_control else 0), ct + (500 if broken_control else 0)),
        )
        bid = cur.lastrowid
        conn.executemany(
            "INSERT INTO items (batch_id, txn_ref, side, account_ref, counterparty,"
            " amount_cents, value_date, channel) VALUES (?,?,?,?,?,?,?,?)",
            [(bid, i["txn_ref"], i["side"], i["account_ref"], i["counterparty"],
              i["amount_cents"], i["value_date"], i["channel"]) for i in items],
        )
    conn.commit()
    conn.close()
    print(f"seeded {args.batches} batches into {args.db} (seed {args.seed})")


if __name__ == "__main__":
    main()
