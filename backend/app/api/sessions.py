"""Chat sessions: list, read, send a message (streamed as Server-Sent Events)."""
import json
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session, delete, select

from app.agents.orchestrator import ACTIVE_SESSIONS, run_turn, stop_turn
from app.db import get_session
from app.attachments import UnsupportedFile, copy_attachment, delete_files, save_upload
from app.llm.providers import model_available, provider_of
from app.preflight import unavailable_report
from app.skill_draft import DraftError, draft_skill
from app.models import Attachment, ChatSession, Message, Role, Run, Tool, now

log = logging.getLogger(__name__)
router = APIRouter(prefix="/sessions", tags=["sessions"])


class NewSession(BaseModel):
    title: str = "New research"
    origin: str = "chat"
    lead_model_tool_id: int | None = None
    lead_effort: str | None = None  # with lead_model_tool_id: its effort (or "auto")


class SessionUpdate(BaseModel):
    """Partial update: only fields present in the request change.
    Send lead_model_tool_id: null to go back to the Lead role's default model.
    Send tool_scope: null to lift a scanner session's data-source limit (use the full team)."""
    title: str | None = None
    lead_model_tool_id: int | None = None
    lead_effort: str | None = None  # sent with lead_model_tool_id: the choice's effort (None: the model's own)
    tool_scope: list[int] | None = None


class Fork(BaseModel):
    message_id: int  # copy the conversation up to and including this message


class Feedback(BaseModel):
    rating: Literal["up", "down"] | None  # None clears it


class SendMessage(BaseModel):
    text: str = ""
    attachment_ids: list[int] = []
    # Set after the user saw the unavailable-sources prompt: the fingerprint they agreed to,
    # and whether to stop asking about that same set for the rest of the session.
    proceed: str | None = None
    remember: bool = False
    hidden: bool = False  # sent by the app (e.g. to start a scanner's analysis); not shown in the chat


def _check_model(db: Session, tool_id: int | None) -> None:
    check_model(db, tool_id)


def check_lead_choice(db: Session, tool_id: int | None, effort: str | None) -> str | None:
    """A Lead model + effort picked in Research: a usable model, and an effort it takes (or Auto)."""
    from app.api.crud import check_choice

    check_model(db, tool_id)
    effort = (effort or "").strip().lower() or None
    if tool_id is None:
        return None
    check_choice(db, tool_id, effort, allow_auto=True)
    return effort


def check_model(db: Session, tool_id: int | None) -> None:
    """A selectable Lead model must be a model whose vendor API key is configured."""
    if tool_id is None:
        return
    t = db.get(Tool, tool_id)
    if t is None or t.kind != "model":
        raise HTTPException(422, "lead_model_tool_id must refer to a model in Tools")
    if not t.enabled:
        raise HTTPException(422, f"{t.name} is disabled in Tools")
    if not model_available(t.config):
        p = provider_of(t.config)
        raise HTTPException(422, f"{t.name} needs an API key: set {p.key_env} in .env and restart the backend")


def _attachment_info(a: Attachment) -> dict[str, Any]:
    return {"id": a.id, "filename": a.filename, "kind": a.kind, "size": a.size}


def record_notice(db: Session, session_id: int, decision: str, report: dict[str, Any], question: str) -> None:
    """Add a record to the conversation of what was unavailable and what the user decided.
    Shown in the chat; never sent to the model."""
    items = [{k: i.get(k) for k in ("role", "tool", "reason", "impact", "gaps", "covered_by")} for i in report["items"]]
    db.add(Message(session_id=session_id, role="notice", visible=True, content=[{
        "type": "notice", "kind": "unavailable_sources", "decision": decision, "summary": report["summary"],
        "items": items, "question": question[:300]}]))


def _visible_messages(db: Session, session_id: int) -> list[dict[str, Any]]:
    """Messages as the UI shows them: user text and assistant text, no tool plumbing."""
    rows = db.exec(select(Message).where(Message.session_id == session_id, Message.visible == True)  # noqa: E712
                   .order_by(Message.id)).all()
    out = []
    for m in rows:
        if m.role == "notice":
            out.append({"id": m.id, "role": "notice", "text": "", "notice": m.content[0] if m.content else {},
                        "created_at": m.created_at.isoformat()})
            continue
        # An assistant message that calls tools is an interim note ("let me check..."),
        # not the answer. It stays in the history and the trace, but not in the chat.
        if m.role == "assistant" and any(b.get("type") == "tool_use" for b in m.content):
            continue
        text = "".join(b.get("text", "") for b in m.content if b.get("type") == "text")
        refs = [b["attachment_id"] for b in m.content if b.get("type") == "attachment_ref"]
        thinking = "".join(b.get("thinking", "") for b in m.content if b.get("type") == "thinking")
        if text.strip() or m.role == "user":
            atts = [_attachment_info(a) for a in db.exec(select(Attachment).where(Attachment.id.in_(refs))).all()] if refs else []
            out.append({"id": m.id, "role": m.role, "text": text, "thinking": thinking, "run_id": m.run_id,
                        "attachments": atts, "model": m.model, "feedback": m.feedback,
                        "created_at": m.created_at.isoformat()})
    return out


@router.get("")
def list_sessions(db: Session = Depends(get_session)) -> list[dict[str, Any]]:
    rows = db.exec(select(ChatSession).where(ChatSession.deleted_at == None)  # noqa: E711 (not in Trash)
                   .order_by(ChatSession.updated_at.desc())).all()
    return [{**r.model_dump(mode="json"), "running": r.id in ACTIVE_SESSIONS} for r in rows]


@router.post("")
def create_session(body: NewSession, db: Session = Depends(get_session)) -> dict[str, Any]:
    effort = check_lead_choice(db, body.lead_model_tool_id, body.lead_effort)
    chat = ChatSession(title=body.title, origin=body.origin, lead_model_tool_id=body.lead_model_tool_id,
                       lead_effort=effort)
    db.add(chat)
    db.commit()
    db.refresh(chat)
    return chat.model_dump(mode="json")


def run_info(db: Session, chat: ChatSession) -> tuple[str | None, str | None]:
    """("skill" | "scanner", its name) when the session (or the one it was forked from) was started
    by a skill or scanner, so its generated first prompt can be shown as a run card."""
    from app.models import Screener, Skill

    seen: set[int] = set()
    while chat is not None and chat.id not in seen:
        seen.add(chat.id)
        kind, _, ident = chat.origin.partition(":")
        if kind in ("skill", "screener"):
            model = Skill if kind == "skill" else Screener
            item = db.get(model, int(ident)) if ident.isdigit() else None
            # A deleted skill/scanner: fall back to the name in the session title ("Name: …").
            name = item.name if item else chat.title.removeprefix("Scanner: ").split(":")[0].split(" (")[0]
            return ("skill" if kind == "skill" else "scanner"), name
        if kind != "fork" or not ident.isdigit():
            return None, None
        chat = db.get(ChatSession, int(ident))
    return None, None


@router.get("/{session_id}")
def get_chat(session_id: int, db: Session = Depends(get_session)) -> dict[str, Any]:
    chat = db.get(ChatSession, session_id)
    if chat is None:
        raise HTTPException(404)
    return {**chat.model_dump(mode="json"), "running": session_id in ACTIVE_SESSIONS,
            **dict(zip(("run_kind", "run_name"), run_info(db, chat))), "messages": _visible_messages(db, session_id)}


@router.patch("/{session_id}")
def update_session(session_id: int, body: SessionUpdate, db: Session = Depends(get_session)) -> dict[str, Any]:
    chat = db.get(ChatSession, session_id)
    if chat is None:
        raise HTTPException(404)
    if "title" in body.model_fields_set:
        title = (body.title or "").strip()
        if not title:
            raise HTTPException(422, "Title cannot be empty")
        chat.title = title[:200]
    if "lead_model_tool_id" in body.model_fields_set:
        chat.lead_effort = check_lead_choice(db, body.lead_model_tool_id, body.lead_effort)
        chat.lead_model_tool_id = body.lead_model_tool_id
    if "tool_scope" in body.model_fields_set:
        chat.tool_scope = body.tool_scope or None
    db.add(chat)
    db.commit()
    db.refresh(chat)
    return chat.model_dump(mode="json")


@router.post("/{session_id}/attachments")
async def upload(session_id: int, file: UploadFile, db: Session = Depends(get_session)) -> dict[str, Any]:
    """Upload a document; send its id with the next message to include it."""
    if db.get(ChatSession, session_id) is None:
        raise HTTPException(404)
    try:
        att = save_upload(db, session_id, file.filename or "upload", await file.read())
    except UnsupportedFile as e:
        raise HTTPException(415, str(e)) from e
    return _attachment_info(att)


@router.delete("/{session_id}/attachments/{attachment_id}")
def remove_attachment(session_id: int, attachment_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    att = db.get(Attachment, attachment_id)
    if att is None or att.session_id != session_id:
        raise HTTPException(404)
    if att.message_id is not None:
        raise HTTPException(409, "This file was already sent and is part of the conversation.")
    delete_files([att])
    db.delete(att)
    db.commit()
    return {"ok": True}


@router.get("/{session_id}/attachments/{attachment_id}")
def download_attachment(session_id: int, attachment_id: int, db: Session = Depends(get_session)) -> FileResponse:
    att = db.get(Attachment, attachment_id)
    if att is None or att.session_id != session_id:
        raise HTTPException(404)
    return FileResponse(att.path, filename=att.filename)


@router.delete("/{session_id}")
def delete_chat(session_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    """Move the session to Trash (Tools → Trash restores it or deletes it permanently)."""
    if session_id in ACTIVE_SESSIONS:
        raise HTTPException(409, "Wait for this session to finish before deleting it.")
    chat = db.get(ChatSession, session_id)
    if chat is None:
        raise HTTPException(404)
    if chat.deleted_at is None:
        chat.deleted_at = now()
        db.add(chat)
        db.commit()
    return {"ok": True, "trashed": True}


def purge_sessions(db: Session, ids: list[int]) -> int:
    """Delete sessions for good: messages, trace and attached files. Returns how many."""
    ids = [i for i in ids if i not in ACTIVE_SESSIONS]
    if not ids:
        return 0
    from app.usage import refresh as refresh_usage

    # Keep the session's usage (Profile → Usage): a last refresh, then the row outlives the session.
    refresh_usage(db, list(db.exec(select(ChatSession).where(ChatSession.id.in_(ids))).all()), status="deleted")
    atts = db.exec(select(Attachment).where(Attachment.session_id.in_(ids))).all()
    delete_files(atts)
    db.exec(delete(Attachment).where(Attachment.session_id.in_(ids)))
    db.exec(delete(Message).where(Message.session_id.in_(ids)))
    db.exec(delete(Run).where(Run.session_id.in_(ids)))
    n = len(db.exec(select(ChatSession.id).where(ChatSession.id.in_(ids))).all())
    db.exec(delete(ChatSession).where(ChatSession.id.in_(ids)))
    db.commit()
    return n


@router.put("/{session_id}/messages/{message_id}/feedback")
def set_feedback(session_id: int, message_id: int, body: Feedback, db: Session = Depends(get_session)) -> dict[str, Any]:
    msg = db.get(Message, message_id)
    if msg is None or msg.session_id != session_id or msg.role != "assistant":
        raise HTTPException(404)
    msg.feedback = body.rating
    db.add(msg)
    db.commit()
    return {"id": msg.id, "feedback": msg.feedback}


@router.post("/{session_id}/fork")
def fork(session_id: int, body: Fork, db: Session = Depends(get_session)) -> dict[str, Any]:
    """Start a new session holding this conversation up to a message, to explore another direction.
    Messages, attachments (files copied) and trace runs are copied, so the two sessions are independent."""
    src = db.get(ChatSession, session_id)
    cut = db.get(Message, body.message_id)
    if src is None or cut is None or cut.session_id != session_id:
        raise HTTPException(404)
    new = ChatSession(title=f"{src.title} (fork)"[:200], origin=f"fork:{session_id}",
                      lead_model_tool_id=src.lead_model_tool_id)
    db.add(new)
    db.flush()

    msgs = db.exec(select(Message).where(Message.session_id == session_id, Message.id <= cut.id)
                   .order_by(Message.id)).all()

    # Copy the trace runs those messages point to (and the specialist runs under them).
    lead_ids = {m.run_id for m in msgs if m.run_id}
    runs = db.exec(select(Run).where(Run.session_id == session_id)).all()
    keep = [r for r in runs if r.id in lead_ids or r.parent_run_id in lead_ids]
    run_map: dict[int, int] = {}
    for r in sorted(keep, key=lambda r: (r.parent_run_id is not None, r.id)):  # parents first
        data = r.model_dump(exclude={"id"})
        data.update(session_id=new.id, parent_run_id=run_map.get(r.parent_run_id) if r.parent_run_id else None)
        copy = Run(**data)
        db.add(copy)
        db.flush()
        run_map[r.id] = copy.id

    att_map: dict[int, int] = {}
    for m in msgs:
        content = []
        for b in m.content:
            if b.get("type") == "attachment_ref":
                old = db.get(Attachment, b["attachment_id"])
                if old is not None and b["attachment_id"] not in att_map:
                    att = copy_attachment(db, old, new.id)
                    att_map[old.id] = att.id
                b = {**b, "attachment_id": att_map.get(b["attachment_id"], b["attachment_id"])}
            content.append(b)
        copy = Message(session_id=new.id, role=m.role, content=content, visible=m.visible, model=m.model,
                       usage=m.usage, feedback=None, run_id=run_map.get(m.run_id) if m.run_id else None)
        db.add(copy)
        db.flush()
        for old_id, new_id in att_map.items():
            att = db.get(Attachment, new_id)
            if att.message_id is None and any(b.get("attachment_id") == new_id for b in content
                                              if b.get("type") == "attachment_ref"):
                att.message_id = copy.id
                db.add(att)
    db.commit()
    db.refresh(new)
    return new.model_dump(mode="json")


@router.post("/{session_id}/skill-draft")
async def skill_draft(session_id: int, db: Session = Depends(get_session)) -> dict[str, Any]:
    """Draft a reusable skill from this conversation, for the user to review and save."""
    if db.get(ChatSession, session_id) is None:
        raise HTTPException(404)
    convo = [m for m in _visible_messages(db, session_id) if m["text"].strip()]
    if not any(m["role"] == "user" for m in convo):
        raise HTTPException(422, "Ask at least one question before saving the conversation as a skill.")
    try:
        draft = await draft_skill(db, convo)
    except DraftError as e:
        raise HTTPException(422, str(e)) from e
    # Pre-select the data categories of the sources this conversation actually used.
    used = {tc["name"] for r in db.exec(select(Run).where(Run.session_id == session_id)).all()
            for tc in (r.tool_calls or [])}
    tools = db.exec(select(Tool).where(Tool.kind != "model")).all()
    cats: list[str] = []
    for t in tools:
        if t.slug in used:
            cats += [c for c in (t.capabilities or ["other"]) if c not in cats]
    draft["categories"] = cats
    draft["source_session_id"] = session_id  # kept with the skill: its summary can draw on this conversation
    return draft


@router.post("/{session_id}/pending/cancel")
def cancel_pending(session_id: int, db: Session = Depends(get_session)) -> dict[str, Any]:
    """The user cancelled a question held back by the unavailable-sources prompt: record it."""
    chat = db.get(ChatSession, session_id)
    if chat is None:
        raise HTTPException(404)
    pending = chat.pending_confirm
    if pending:
        record_notice(db, session_id, "cancelled", pending["report"],
                      "(scanner analysis)" if pending.get("hidden") else pending["text"])
        chat.pending_confirm = None
        db.add(chat)
        db.commit()
    return {"text": "" if (pending or {}).get("hidden") else (pending or {}).get("text", "")}


class EstimateRequest(BaseModel):
    questions: list[str]


@router.post("/{session_id}/stop")
def stop(session_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    """Stop the question this session is working on (and any queued stages). What finished is kept."""
    if db.get(ChatSession, session_id) is None:
        raise HTTPException(404)
    return {"stopped": stop_turn(session_id)}


@router.post("/{session_id}/estimate")
def estimate_questions(session_id: int, body: EstimateRequest, db: Session = Depends(get_session)) -> dict[str, Any]:
    """Rough token and cost estimate for each follow-up question (no model is called)."""
    from app.estimate import estimate

    try:
        return estimate(db, session_id, body.questions[:10])
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.get("/{session_id}/runs")
def runs(session_id: int, db: Session = Depends(get_session)) -> list[dict[str, Any]]:
    """Trace of every Lead and specialist run in this session."""
    rows = db.exec(select(Run).where(Run.session_id == session_id).order_by(Run.id)).all()
    return [r.model_dump(mode="json") for r in rows]


def _run_or_404(db: Session, session_id: int, run_id: int) -> Run:
    run = db.get(Run, run_id)
    if run is None or run.session_id != session_id:
        raise HTTPException(404)
    return run


def _report_markdown(run: Run, role_name: str, title: str) -> str:
    when = (run.finished_at or run.started_at).strftime("%Y-%m-%d %H:%M UTC")
    head = f"# {role_name} report\n\n*Session: {title or 'Untitled'} · {when} · {run.model or 'unknown model'}*\n\n"
    body = f"## Question\n\n{run.input}\n\n## Report\n\n{run.output or '(no report)'}\n"
    if run.error:
        body += f"\n> {run.error}\n"
    return head + body


@router.get("/{session_id}/runs/{run_id}")
def run_report(session_id: int, run_id: int, db: Session = Depends(get_session)) -> dict[str, Any]:
    """One run (a specialist's report or a Lead turn) with its member's name and the session title."""
    run = _run_or_404(db, session_id, run_id)
    role = db.exec(select(Role).where(Role.slug == run.role_slug)).first()
    chat = db.get(ChatSession, session_id)
    return {**run.model_dump(mode="json"), "role_name": role.name if role else run.role_slug,
            "session_title": chat.title if chat else ""}


@router.get("/{session_id}/runs/{run_id}/report.md")
def run_report_markdown(session_id: int, run_id: int, db: Session = Depends(get_session)) -> Response:
    """The report as a Markdown file, to save or share."""
    run = _run_or_404(db, session_id, run_id)
    role = db.exec(select(Role).where(Role.slug == run.role_slug)).first()
    chat = db.get(ChatSession, session_id)
    name = role.name if role else run.role_slug
    filename = f"{name.lower().replace(' ', '-')}-report-{run.id}.md"
    return Response(_report_markdown(run, name, chat.title if chat else ""), media_type="text/markdown",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/{session_id}/messages")
async def send(session_id: int, body: SendMessage, db: Session = Depends(get_session)) -> StreamingResponse:
    chat = db.get(ChatSession, session_id)
    if chat is None:
        raise HTTPException(404)
    if session_id in ACTIVE_SESSIONS:
        raise HTTPException(409, "This session is still working on the previous question.")
    if chat.deleted_at is not None:
        raise HTTPException(409, "This session is in Trash. Restore it to ask more.")
    if not body.text.strip() and not body.attachment_ids:
        raise HTTPException(422, "Type a question or attach a file.")
    text = body.text.strip() or "Please analyse the attached document(s)."

    # Some assigned data sources are down: ask the user before running. The held question is kept
    # on the session (so the prompt survives switching screens) and the decision is recorded.
    report = unavailable_report(db, chat.next_turn_tool_scope or chat.tool_scope)
    excluded: list[str] = []
    if report:
        fp = report["fingerprint"]
        explicit, remembered = body.proceed == fp, chat.ack_unavailable == fp
        if not (explicit or remembered):
            atts = db.exec(select(Attachment).where(Attachment.id.in_(body.attachment_ids))).all() if body.attachment_ids else []
            chat.pending_confirm = {"text": body.text, "attachments": [_attachment_info(a) for a in atts],
                                    "report": report, "hidden": body.hidden, "at": now().isoformat()}
            db.add(chat)
            db.commit()
            event = {"type": "confirm_needed", **report}
            return StreamingResponse(iter([f"data: {json.dumps(event)}\n\n"]), media_type="text/event-stream")
        decision = "continued_remember" if (explicit and body.remember) else "continued" if explicit else "remembered"
        if body.remember:
            chat.ack_unavailable = fp
        record_notice(db, session_id, decision, report, "(scanner analysis)" if body.hidden else text)
        chat.pending_confirm = None
        db.add(chat)
        db.commit()
        excluded = [f"{i['tool']} ({i['role']}: {i['reason']})" for i in report["items"]]

    async def events():
        try:
            async for event in run_turn(session_id, text, body.attachment_ids, excluded, hidden=body.hidden):
                yield f"data: {json.dumps(event, default=str)}\n\n"
        except Exception as e:
            log.exception("Session %s: turn failed", session_id)
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
