"""Batch control-total validation. Runs before any matching."""
from datetime import datetime, timezone

NOW = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")


def check_batch(conn, batch_id, actor="system"):
    batch = conn.execute("SELECT * FROM batches WHERE id=?", (batch_id,)).fetchone()
    if batch is None:
        raise LookupError(f"batch {batch_id} not found")

    actual = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(amount_cents),0) AS t FROM items WHERE batch_id=?",
        (batch_id,),
    ).fetchone()

    count_ok = actual["n"] == batch["control_count"]
    total_ok = actual["t"] == batch["control_total_cents"]
    ok = count_ok and total_ok

    conn.execute(
        "UPDATE batches SET status=? WHERE id=?",
        ("validated" if ok else "stopped", batch_id),
    )

    if ok:
        conn.execute(
            "INSERT INTO events (entity, entity_id, actor, action, payload_json, created_at)"
            " VALUES (?,?,?,?,?,?)",
            ("batch", batch_id, actor, "control_pass", None, NOW()),
        )
    else:
        conn.execute(
            "INSERT INTO events (entity, entity_id, actor, action, payload_json, created_at)"
            " VALUES (?,?,?,?,?,?)",
            ("batch", batch_id, actor, "control_fail",
             f'{{"count_delta":{actual["n"] - batch["control_count"]},'
             f'"total_delta":{actual["t"] - batch["control_total_cents"]}}}', NOW()),
        )

    conn.commit()
    return ok, {
        "count_delta": actual["n"] - batch["control_count"],
        "total_delta": actual["t"] - batch["control_total_cents"],
    }
