"""SQLite schema and connection helpers."""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "recon.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS batches (
  id INTEGER PRIMARY KEY,
  batch_ref TEXT UNIQUE NOT NULL,
  source TEXT NOT NULL,
  value_date TEXT NOT NULL,
  cutoff TEXT NOT NULL,
  control_count INTEGER NOT NULL,
  control_total_cents INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'received'
);

CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY,
  batch_id INTEGER NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
  txn_ref TEXT NOT NULL,
  side TEXT NOT NULL CHECK (side IN ('debit','credit')),
  account_ref TEXT NOT NULL,
  counterparty TEXT,
  amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
  value_date TEXT NOT NULL,
  channel TEXT NOT NULL,
  raw_row TEXT,
  status TEXT NOT NULL DEFAULT 'unmatched'
);

CREATE TABLE IF NOT EXISTS matches (
  id INTEGER PRIMARY KEY,
  debit_item_id INTEGER NOT NULL REFERENCES items(id),
  credit_item_id INTEGER NOT NULL REFERENCES items(id),
  rule TEXT NOT NULL,
  score INTEGER NOT NULL,
  matched_at TEXT NOT NULL,
  matched_by TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS breaks (
  id INTEGER PRIMARY KEY,
  item_id INTEGER NOT NULL REFERENCES items(id),
  type TEXT NOT NULL,
  severity TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'open',
  owner TEXT,
  opened_at TEXT NOT NULL,
  sla_due_at TEXT NOT NULL,
  closed_at TEXT,
  resolution_note TEXT
);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  entity TEXT NOT NULL,
  entity_id INTEGER NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  payload_json TEXT,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_items_batch ON items(batch_id, side, status);
CREATE INDEX IF NOT EXISTS idx_breaks_state ON breaks(state, severity);
"""


def connect(path=DB_PATH):
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(path=DB_PATH):
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()
