"""Excel export of the exception queue and control report."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font


def queue_workbook(conn):
    wb = Workbook()
    ws = wb.active
    ws.title = "Exceptions"
    headers = ["Break ID", "Batch", "Txn Ref", "Side", "Amount", "Type", "Severity",
               "State", "Owner", "Opened", "SLA Due"]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
    rows = conn.execute(
        "SELECT br.id, i.batch_id, i.txn_ref, i.side, i.amount_cents, br.type, br.severity,"
        " br.state, br.owner, br.opened_at, br.sla_due_at FROM breaks br"
        " JOIN items i ON i.id=br.item_id ORDER BY br.sla_due_at").fetchall()
    for r in rows:
        ws.append([r[0], r[1], r[2], r[3], r[4] / 100, r[5], r[6], r[7], r[8], r[9], r[10]])
    for col, width in zip("ABCDEFGHIJK", (8, 8, 14, 8, 12, 20, 10, 14, 12, 20, 20)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"

    ctl = wb.create_sheet("Control")
    ctl.append(["Batch", "Ref", "Control Count", "Actual Count", "Delta",
                "Control Total", "Actual Total", "Delta", "Status"])
    for c in ctl[1]:
        c.font = Font(bold=True)
    for b in conn.execute("SELECT b.*, (SELECT COUNT(*) FROM items i WHERE i.batch_id=b.id) n,"
                          " (SELECT COALESCE(SUM(amount_cents),0) FROM items i WHERE i.batch_id=b.id) t"
                          " FROM batches b").fetchall():
        ctl.append([b["id"], b["batch_ref"], b["control_count"], b["n"], b["n"] - b["control_count"],
                    b["control_total_cents"] / 100, b["t"] / 100,
                    (b["t"] - b["control_total_cents"]) / 100, b["status"]])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
