import pytest

from app import control, models


@pytest.fixture
def conn():
    c = models.connect(":memory:")
    c.executescript(models.SCHEMA)
    yield c
    c.close()


def add_batch(conn, cc, ct):
    cur = conn.execute(
        "INSERT INTO batches (batch_ref, source, value_date, cutoff, control_count, control_total_cents)"
        " VALUES ('B1','ledger','2026-12-21','2026-12-21',?,?)", (cc, ct))
    conn.commit()
    return cur.lastrowid


def add_item(conn, bid, side, cents, ref="PMT-1", day="2026-12-21", party="ACME"):
    conn.execute(
        "INSERT INTO items (batch_id, txn_ref, side, account_ref, counterparty, amount_cents,"
        " value_date, channel) VALUES (?,?,?,?,?,?,?, 'eft')",
        (bid, ref, side, "AC1", party, cents, day))
    conn.commit()


def test_balanced_batch_validates(conn):
    bid = add_batch(conn, 1, 1000)
    add_item(conn, bid, "debit", 1000)
    ok, _ = control.check_batch(conn, bid)
    assert ok
    assert conn.execute("SELECT status FROM batches WHERE id=?", (bid,)).fetchone()[0] == "validated"


def test_count_mismatch_stops(conn):
    bid = add_batch(conn, 5, 1000)
    add_item(conn, bid, "debit", 1000)
    ok, deltas = control.check_batch(conn, bid)
    assert not ok and deltas["count_delta"] == -4
    assert conn.execute("SELECT status FROM batches WHERE id=?", (bid,)).fetchone()[0] == "stopped"


def test_total_mismatch_stops(conn):
    bid = add_batch(conn, 1, 999)
    add_item(conn, bid, "debit", 1000)
    ok, deltas = control.check_batch(conn, bid)
    assert not ok and deltas["total_delta"] == 1
