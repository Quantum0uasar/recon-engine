"""Run control checks and reconciliation across all batches."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import control, engine, models  # noqa: E402


def main():
    conn = models.connect()
    ids = [r[0] for r in conn.execute("SELECT id FROM batches ORDER BY id")]
    stopped = matched = breaks = 0
    for bid in ids:
        ok, _ = control.check_batch(conn, bid, actor="runner")
        if not ok:
            stopped += 1
            continue
        out = engine.reconcile(conn, bid, actor="runner")
        matched += out["matched"]
        breaks += out["breaks"]
    conn.close()
    print(f"batches={len(ids)} stopped={stopped} matched={matched} breaks={breaks}")


if __name__ == "__main__":
    main()
