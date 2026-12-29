"""FastAPI app: batch control, exception queue, dashboard, export."""
import os
from datetime import datetime, timezone
from typing import Literal

from dotenv import load_dotenv

load_dotenv()

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from pydantic import BaseModel, Field

from . import assistant, control, engine, export, models

assistant.log_config_problems()

templates = Jinja2Templates(directory="app/templates")


def _ts(value):
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value).strftime("%m-%d %H:%M")
    except ValueError:
        return str(value)[:16].replace("T", " ")


templates.env.filters["ts"] = _ts
templates.env.globals["tour_steps"] = assistant.TOUR_STEPS
app = FastAPI(title="recon-engine")
app.mount("/static", StaticFiles(directory="app/static"), name="static")

ALLOWED = {
    "open": ["investigating"],
    "investigating": ["escalated", "resolved"],
    "escalated": ["resolved"],
    "resolved": ["closed"],
    "closed": [],
}

NOW = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")


def db():
    conn = models.connect()
    try:
        yield conn
    finally:
        conn.close()


def event(conn, entity, entity_id, actor, action, payload=None):
    conn.execute(
        "INSERT INTO events (entity, entity_id, actor, action, payload_json, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (entity, entity_id, actor, action, payload, NOW()),
    )


@app.get("/")
def root():
    return RedirectResponse("/batches")


@app.get("/batches")
def batches(request: Request, conn=Depends(db)):
    rows = conn.execute(
        "SELECT b.*, (SELECT COUNT(*) FROM items i WHERE i.batch_id=b.id) AS n,"
        " (SELECT COUNT(*) FROM breaks br JOIN items i2 ON i2.id=br.item_id"
        "  WHERE i2.batch_id=b.id) AS nb FROM batches b ORDER BY b.id DESC"
    ).fetchall()
    return templates.TemplateResponse(request, "batches.html", {"rows": rows})


@app.get("/batches/{batch_id}")
def batch(batch_id: int, request: Request, conn=Depends(db)):
    b = conn.execute("SELECT * FROM batches WHERE id=?", (batch_id,)).fetchone()
    if b is None:
        raise HTTPException(404)
    items = conn.execute(
        "SELECT * FROM items WHERE batch_id=? ORDER BY id LIMIT 60", (batch_id,)).fetchall()
    breaks = conn.execute(
        "SELECT br.*, i.txn_ref, i.amount_cents FROM breaks br JOIN items i ON i.id=br.item_id"
        " WHERE i.batch_id=? ORDER BY br.sla_due_at", (batch_id,)).fetchall()
    n = conn.execute("SELECT COUNT(*) c, COALESCE(SUM(amount_cents),0) t FROM items WHERE batch_id=?",
                     (batch_id,)).fetchone()
    deltas = {"count": n["c"] - b["control_count"], "total": n["t"] - b["control_total_cents"]}
    return templates.TemplateResponse(
        request, "batch.html", {"b": b, "items": items, "breaks": breaks, "deltas": deltas})


@app.post("/batches/{batch_id}/control")
def run_control(batch_id: int, conn=Depends(db)):
    control.check_batch(conn, batch_id, actor="analyst")
    return RedirectResponse(f"/batches/{batch_id}", status_code=303)


@app.post("/batches/{batch_id}/reconcile")
def run_reconcile(batch_id: int, conn=Depends(db)):
    try:
        engine.reconcile(conn, batch_id, actor="analyst")
    except (ValueError, LookupError):
        pass
    return RedirectResponse(f"/batches/{batch_id}", status_code=303)


@app.get("/queue")
def queue(request: Request, type: str = "", severity: str = "", state: str = "",
          owner: str = "", conn=Depends(db)):
    sql = ("SELECT br.*, i.txn_ref, i.amount_cents, i.side, i.batch_id FROM breaks br"
           " JOIN items i ON i.id=br.item_id WHERE 1=1")
    args = []
    for col, val in (("br.type", type), ("br.severity", severity),
                     ("br.state", state), ("br.owner", owner)):
        if val:
            sql += f" AND {col}=?"
            args.append(val)
    sql += " ORDER BY br.sla_due_at LIMIT 300"
    rows = conn.execute(sql, args).fetchall()
    counts = conn.execute("SELECT type, COUNT(*) c FROM breaks GROUP BY type ORDER BY c DESC").fetchall()
    return templates.TemplateResponse(request, "queue.html", {
        "rows": rows, "counts": counts,
        "f": {"type": type, "severity": severity, "state": state, "owner": owner}})


@app.get("/breaks/{break_id}")
def break_detail(break_id: int, request: Request, conn=Depends(db)):
    br = conn.execute("SELECT * FROM breaks WHERE id=?", (break_id,)).fetchone()
    if br is None:
        raise HTTPException(404)
    item = conn.execute("SELECT * FROM items WHERE id=?", (br["item_id"],)).fetchone()
    events = conn.execute(
        "SELECT * FROM events WHERE entity='break' AND entity_id=? ORDER BY id DESC",
        (break_id,)).fetchall()
    return templates.TemplateResponse(request, "break.html", {
        "br": br, "item": item, "events": events, "allowed": ALLOWED.get(br["state"], []),
        "escalation": engine.ESCALATION_CENTS})


@app.post("/breaks/{break_id}/transition")
def transition(break_id: int, to: str = Form(...), note: str = Form(""),
               actor: str = Form("analyst"), role: str = Form("analyst"), conn=Depends(db)):
    br = conn.execute("SELECT * FROM breaks WHERE id=?", (break_id,)).fetchone()
    if br is None:
        raise HTTPException(404)
    if to not in ALLOWED.get(br["state"], []):
        raise HTTPException(400, f"{br['state']} -> {to} not allowed")
    item = conn.execute("SELECT amount_cents FROM items WHERE id=?", (br["item_id"],)).fetchone()
    if to == "escalated" and item["amount_cents"] >= engine.ESCALATION_CENTS and role != "supervisor":
        raise HTTPException(403, "supervisor required above threshold")
    closed = NOW() if to == "closed" else None
    conn.execute("UPDATE breaks SET state=?, owner=?, resolution_note=?, closed_at=? WHERE id=?",
                 (to, actor, note or br["resolution_note"], closed, break_id))
    event(conn, "break", break_id, actor, f"transition:{br['state']}->{to}", note)
    conn.commit()
    return RedirectResponse(f"/breaks/{break_id}", status_code=303)


@app.get("/dashboard")
def dashboard(request: Request, conn=Depends(db)):
    totals = conn.execute("SELECT COUNT(*) c FROM items").fetchone()
    matched = conn.execute("SELECT COUNT(*) c FROM items WHERE status='matched'").fetchone()
    open_b = conn.execute("SELECT COUNT(*) c FROM breaks WHERE state IN ('open','investigating','escalated')").fetchone()
    by_type = conn.execute("SELECT type, COUNT(*) c, SUM(i.amount_cents) t FROM breaks br"
                           " JOIN items i ON i.id=br.item_id GROUP BY type ORDER BY c DESC").fetchall()
    aging = conn.execute(
        "SELECT CASE WHEN d<=1 THEN '0-1' WHEN d<=3 THEN '2-3' WHEN d<=7 THEN '4-7' ELSE '8+' END b,"
        " COUNT(*) c, SUM(i.amount_cents) t FROM (SELECT br.id, julianday('now')-julianday(br.opened_at) d,"
        " br.item_id FROM breaks br WHERE br.state NOT IN ('closed')) x JOIN items i ON i.id=x.item_id"
        " GROUP BY b ORDER BY b").fetchall()
    exposure = conn.execute("SELECT COALESCE(SUM(i.amount_cents),0) t FROM breaks br"
                            " JOIN items i ON i.id=br.item_id WHERE br.state NOT IN ('closed')").fetchone()
    rate = (matched["c"] / totals["c"] * 100) if totals["c"] else 0
    return templates.TemplateResponse(request, "dashboard.html", {
        "totals": totals["c"], "matched": matched["c"], "rate": rate, "open": open_b["c"],
        "by_type": by_type, "aging": aging, "exposure": exposure["t"]})


@app.exception_handler(assistant.AssistantError)
def assistant_error(request: Request, exc: assistant.AssistantError):
    return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=exc.status)


def client_ip(request: Request):
    return request.client.host if request.client else "unknown"


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class Ask(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=20)
    page: str = Field("", max_length=120)


@app.post("/assistant")
def ask(body: Ask, request: Request):
    assistant.check_rate("chat", client_ip(request), assistant.CHAT_PER_MINUTE)
    reply_id, text = assistant.answer([m.model_dump() for m in body.messages], body.page)
    return {"id": reply_id, "text": text}


class Say(BaseModel):
    source: Literal["tour", "reply"]
    id: str = Field(min_length=1, max_length=40)


@app.post("/speak")
def say(body: Say, request: Request):
    assistant.check_rate("speech", client_ip(request), assistant.SPEECH_PER_MINUTE)
    audio = assistant.speak(assistant.speech_text(body.source, body.id))
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@app.get("/guide")
def guide(request: Request):
    return templates.TemplateResponse(request, "guide.html", {})


@app.get("/runbook")
def runbook(request: Request):
    return templates.TemplateResponse(request, "runbook.html", {})


@app.get("/export/queue.xlsx")
def export_queue(conn=Depends(db)):
    buf = export.queue_workbook(conn)
    return StreamingResponse(
        buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="exception-queue.xlsx"'})
