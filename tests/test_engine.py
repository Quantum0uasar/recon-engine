import pytest

from app import control, engine, models


@pytest.fixture
def conn():
    c = models.connect(":memory:")
    c.executescript(models.SCHEMA)
    yield c
    c.close()


def batch(conn, cc, ct, cutoff="2026-12-21"):
    cur = conn.execute(
        "INSERT INTO batches (batch_ref, source, value_date, cutoff, control_count, control_total_cents)"
        " VALUES ('B1','ledger','2026-12-21',?,?,?)", (cutoff, cc, ct))
    conn.commit()
    return cur.lastrowid


def item(conn, bid, side, cents, ref, day="2026-12-21", party="ACME"):
    cur = conn.execute(
        "INSERT INTO items (batch_id, txn_ref, side, account_ref, counterparty, amount_cents,"
        " value_date, channel) VALUES (?,?,?,?,?,?,?, 'eft')",
        (bid, ref, side, "AC1", party, cents, day))
    conn.commit()
    return cur.lastrowid


def test_exact_match(conn):
    bid = batch(conn, 2, 2000)
    item(conn, bid, "debit", 1000, "PMT-1")
    item(conn, bid, "credit", 1000, "PMT-1")
    assert control.check_batch(conn, bid)[0]
    assert engine.reconcile(conn, bid) == {"matched": 1, "breaks": 0}


def test_ref_norm_match(conn):
    bid = batch(conn, 2, 2000)
    item(conn, bid, "debit", 1000, "PMT-1")
    item(conn, bid, "credit", 1000, "pmt 1")
    assert control.check_batch(conn, bid)[0]
    assert engine.reconcile(conn, bid)["matched"] == 1


def test_tolerance_match(conn):
    bid = batch(conn, 2, 2003)
    item(conn, bid, "debit", 1000, "PMT-77")
    item(conn, bid, "credit", 1003, "PMT-77")
    assert control.check_batch(conn, bid)[0]
    assert engine.reconcile(conn, bid)["matched"] == 1


def test_date_window_match(conn):
    bid = batch(conn, 2, 2000)
    item(conn, bid, "debit", 1000, "PMT-1", day="2026-12-20")
    item(conn, bid, "credit", 1000, "PMT-9", day="2026-12-21")
    assert control.check_batch(conn, bid)[0]
    assert engine.reconcile(conn, bid)["matched"] == 1


def test_split_match(conn):
    bid = batch(conn, 3, 2000)
    item(conn, bid, "debit", 400, "PMT-1")
    item(conn, bid, "debit", 600, "PMT-2")
    item(conn, bid, "credit", 1000, "PMT-3")
    assert control.check_batch(conn, bid)[0]
    out = engine.reconcile(conn, bid)
    assert out["matched"] == 2 and out["breaks"] == 0


def test_duplicate_classified(conn):
    bid = batch(conn, 3, 3000)
    item(conn, bid, "debit", 1000, "PMT-1")
    item(conn, bid, "debit", 1000, "PMT-1")
    item(conn, bid, "credit", 1000, "PMT-1")
    assert control.check_batch(conn, bid)[0]
    engine.reconcile(conn, bid)
    types = {r[0] for r in conn.execute("SELECT type FROM breaks")}
    assert "duplicate" in types


def test_cutoff_classified(conn):
    bid = batch(conn, 2, 2000)
    item(conn, bid, "debit", 1000, "PMT-1", day="2026-12-25")
    item(conn, bid, "credit", 1000, "PMT-2")
    assert control.check_batch(conn, bid)[0]
    engine.reconcile(conn, bid)
    types = {r[0] for r in conn.execute("SELECT type FROM breaks")}
    assert "cutoff_violation" in types


def test_missing_counterparty_classified(conn):
    bid = batch(conn, 2, 2000)
    item(conn, bid, "debit", 1000, "PMT-1", party="")
    item(conn, bid, "credit", 1000, "PMT-2")
    assert control.check_batch(conn, bid)[0]
    engine.reconcile(conn, bid)
    types = {r[0] for r in conn.execute("SELECT type FROM breaks")}
    assert "missing_counterparty" in types


def test_orphan_classified(conn):
    bid = batch(conn, 1, 1000)
    item(conn, bid, "credit", 1000, "PMT-1")
    assert control.check_batch(conn, bid)[0]
    engine.reconcile(conn, bid)
    assert conn.execute("SELECT type FROM breaks").fetchone()[0] == "orphan_credit"


def test_stopped_batch_refuses(conn):
    bid = batch(conn, 99, 1000)
    with pytest.raises(ValueError):
        engine.reconcile(conn, bid)
