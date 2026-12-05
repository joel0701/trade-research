"""Runs one Lead Analyst turn in a chat session.

The Lead gets one `consult_<role>` tool per enabled specialist. Calling it runs that
specialist's own agent loop (its model, prompt and tools) and returns its findings.
Specialists consulted in the same turn run in parallel.
"""
import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any

from sqlmodel import Session, select

from app.agents.loop import Emit, ModelConfig, run_agent
from app.db import engine
from app.attachments import expand_refs
from app.llm.claude_features import default_effort, supports_message_effort
from app.llm.convert import EFFORT_CHANGE, effort_change
from app.llm.effort import AUTO, auto_effort
from app.llm.choices import final_level
from app.llm.mock_loop import mock_mode
from app.market_time import market_clock
from app.llm.providers import model_available
from app.models import Attachment, ChatSession, Message, Role, Run, Tool, now
from app.tools.registry import Toolbox, safe_name

log = logging.getLogger(__name__)
_running: set[asyncio.Task] = set()
# Sessions with a turn in progress. In-memory, so it assumes one backend process
# (true locally; revisit before running several instances on AWS).
ACTIVE_SESSIONS: set[int] = set()
# The background task running each session's turn, so the user can stop it (stop_turn).
_TURN_TASKS: dict[int, asyncio.Task] = {}
STOPPED = "Stopped by you."


def stop_turn(session_id: int) -> bool:
    """Stop the turn running in a session: the Lead and any specialists still working stop where they are.
    What finished is kept (runs, tool results, the partial answer as a notice). False if nothing is running."""
    task = _TURN_TASKS.get(session_id)
    if task is None or task.done():
        return False
    task.cancel()
    return True


class TurnInProgress(Exception):
    pass


def mark_interrupted_runs() -> int:
    """On startup, any run still 'running' was cut off by a restart; record that."""
    with Session(engine) as db:
        stale = db.exec(select(Run).where(Run.status == "running")).all()
        for r in stale:
            r.status, r.error, r.finished_at = "error", "Interrupted: the backend restarted during this run.", now()
            db.add(r)
        db.commit()
        return len(stale)

# Every specialist reports in this format, so the Lead can see each figure's source and date and what's missing.
SPECIALIST_SUFFIX = """

You are a specialist on a research team and report to the Lead Analyst, not the end user.
Use your tools to gather evidence; don't rely on memory for prices, dates or recent events. Be concise and
factual: no padding, and don't restate the question.

Reply in this format:
## Findings
- One bullet per finding: the figure or fact, its date or as-of time, and its source (tool name or URL).
## Assessment
Two to four sentences: what the findings mean for the question, with your confidence (high, medium or low) and why.
## Gaps and conflicts
Data you couldn't get, data that is delayed or stale (say how old), and sources that disagree. "None" if there are none.

Now: {clock}"""

# The Lead's system prompt stays the same from turn to turn (so the conversation stays cached): the date
# and anything specific to one turn go in a system message after the question (see _turn_note).
LEAD_SUFFIX = """

Your team (consult them with the consult_* tools; call several at once when their work is independent):
{team}
Consult only the specialists the question needs. Simple questions may need none.
Ask each specialist once per question: put every ticker and sub-question in that one consult (e.g. one
News Analyst consult covering all three tickers, not one per ticker). Make all the consults you need in
the same step, in parallel, then write your answer. Consult the same specialist again only if its first
answer left a specific gap. Limits per question: {max_consults} consult(s) per specialist, {max_total} in total.
Documents the user attaches are visible only to you. When a specialist needs their contents,
put the relevant figures or excerpts in the consult context.
Each question comes with a system note giving the current date and time (and sometimes instructions for that
question): use it for dates and to judge how recent data is.
This is research and education, not personalised financial advice."""
# Shown in the team list for a member that runs after the others (Role.run_after_team).
AFTER_TEAM_NOTE = (" Runs after the other specialists you consult in the same step and receives their findings, "
                   "so consult it together with them.")


# Every Lead answer ends with suggested follow-up questions; the UI makes them clickable and puts the
# first one in the input box (Tab to use it).
NEXT_STEPS_HEADING = "### Suggested next steps"
NEXT_STEPS = (
    f'End your answer with a section headed exactly "{NEXT_STEPS_HEADING}": 1 to 3 bullets, each a specific '
    "follow-up research question the user could ask next, building on this answer and naming the tickers "
    'involved (for example: "What\'s the technical setup for CRWV and HIMS?"). Don\'t suggest what this answer '
    "already covers. Write each bullet as the question itself, in plain text, with nothing after the section."
)

# Consult limits per question. Strict team mode (a model setting, off by default) is tighter: each
# consult is another round for the Lead and every report must be re-read, which is slow on local models.
MAX_CONSULTS_PER_ROLE = 2  # keeps a model from fanning out one consult per ticker
MAX_CONSULTS_TOTAL = 5
STRICT_MAX_PER_ROLE = 1
STRICT_MAX_TOTAL = 3
STRICT_REPORT_CHARS = 6000  # in strict mode, longer specialist reports are trimmed before the Lead reads them
STRICT_CONCISE = ("\n\nReply concisely: key findings, numbers and sources only, about 250 words.")
STRICT_LEAD_NOTE = ("\n\nStrict team mode: consult as few specialists as the question needs, all in one step, "
                    "then answer.")


def consult_limits(model: "ModelConfig") -> tuple[int, int, bool]:
    """(per specialist, total, strict) for a Lead running on `model`."""
    if model.strict_team:
        return STRICT_MAX_PER_ROLE, STRICT_MAX_TOTAL, True
    return MAX_CONSULTS_PER_ROLE, MAX_CONSULTS_TOTAL, False


MOCK_MODEL = ModelConfig(model_id="mock", provider="mock", effort=None, max_tokens=1000)


def _config_for(t: Tool | None, level: str | None) -> ModelConfig:
    """A model choice as a run config: the model at the chosen level, or at its own default level (a
    default's: the level set in Settings). A level the model doesn't take becomes the nearest it does."""
    from dataclasses import replace

    from app.llm.choices import fit
    from app.llm.tiers import resolve

    if t is None:
        return ModelConfig()
    cfg = resolve(t.config)
    return replace(ModelConfig.from_tool_config(t.config), effort=fit(cfg, level or cfg.get("effort")))


def _model_for(role: Role, tools: dict[int, Tool]) -> ModelConfig:
    """The role's model at the role's effort (its model + effort choice in Team)."""
    if mock_mode():  # MOCK_LLM=1: every role uses the free mock
        return MOCK_MODEL
    t = tools.get(role.model_tool_id) if role.model_tool_id else None
    return _config_for(t, None if role.effort == AUTO else role.effort)


def _start_run(session_id: int, role: Role, text: str, parent: int | None, model: ModelConfig | None = None) -> int:
    with Session(engine) as db:
        run = Run(session_id=session_id, role_slug=role.slug, input=text, parent_run_id=parent,
                  model=model.model_id if model else None,
                  effort=(model.message_effort or model.effort) if model else None)
        db.add(run)
        db.commit()
        return run.id


def _finish_run(run_id: int, result: Any, error: str | None = None) -> None:
    with Session(engine) as db:
        run = db.get(Run, run_id)
        run.output = result.text if result else ""
        run.tool_calls = result.tool_calls if result else []
        run.usage = result.usage if result else {}
        run.error = error or (result.error if result else None)
        run.status = "error" if run.error else "ok"
        if result is not None and getattr(result, "raised_effort", None):
            run.effort = f"{run.effort or 'default'} → {result.raised_effort}"  # planning → final analysis
        run.finished_at = now()
        db.add(run)
        db.commit()


def _record_stop(session_id: int, partial: str, model_id: str | None) -> None:
    """Note in the chat that the user stopped the answer, with what it had written so far."""
    try:
        with Session(engine) as db:
            db.add(Message(session_id=session_id, role="notice", visible=True, content=[{
                "type": "notice", "kind": "stopped", "partial": partial[:20000], "model": model_id}]))
            db.commit()
    except Exception:
        log.exception("Session %s: couldn't record the stop", session_id)


def _record_error(session_id: int, message: str, model_id: str | None) -> None:
    """Keep a failed turn's error in the chat (a notice, never sent to the model), so it's still
    there after leaving the session and coming back."""
    try:
        with Session(engine) as db:
            db.add(Message(session_id=session_id, role="notice", visible=True, content=[{
                "type": "notice", "kind": "error", "message": message[:2000], "model": model_id}]))
            db.commit()
    except Exception:
        log.exception("Couldn't save the error notice for session %s", session_id)


def repair_history(msgs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop what the API would reject in a stored conversation: an assistant tool_use turn left without
    results (e.g. after a crash), and a per-turn system note not followed by an answer (a turn that
    failed). Deterministic, so the same history always gives the same (cacheable) prefix."""
    out: list[dict[str, Any]] = []
    for i, m in enumerate(msgs):
        if m["role"] == "system" and effort_change(m["content"]) is None:
            nxt = msgs[i + 1] if i + 1 < len(msgs) else None
            if nxt is None or nxt["role"] != "assistant":
                continue
        has_tool_use = m["role"] == "assistant" and any(b.get("type") == "tool_use" for b in m["content"])
        nxt = msgs[i + 1] if i + 1 < len(msgs) else None
        answered = nxt is not None and nxt["role"] == "user" and any(
            b.get("type") == "tool_result" for b in nxt["content"])
        if has_tool_use and not answered:
            continue
        out.append(m)
    return out


async def consult(specialist: Role, question: str, session_id: int, tools: dict[int, Tool],
                  emit: Emit, parent_run: int) -> str:
    model = _model_for(specialist, tools)
    run_id = _start_run(session_id, specialist, question, parent_run, model)
    await emit({"type": "specialist_start", "role": specialist.slug, "name": specialist.name, "question": question})
    result = None
    try:
        async with Toolbox([tools[i] for i in specialist.tool_ids if i in tools]) as toolbox:
            result = await run_agent(
                model=model,
                system=specialist.system_prompt + SPECIALIST_SUFFIX.format(clock=market_clock()),
                messages=[{"role": "user", "content": question}],
                toolbox=toolbox, emit=emit, stream_text=False,
                max_iterations=specialist.max_iterations, source=specialist.slug,
            )
        _finish_run(run_id, result)
        answer = result.text or "(no findings)"
        if result.error:
            answer += f"\n[note: {result.error}]"
    except asyncio.CancelledError:
        _finish_run(run_id, result, error=STOPPED)
        raise
    except Exception as e:
        log.exception("Specialist %s failed", specialist.slug)
        _finish_run(run_id, result, error=str(e))
        answer = f"{specialist.name} failed: {e}"
    await emit({"type": "specialist_end", "role": specialist.slug, "name": specialist.name, "summary": answer[:300]})
    return answer


async def run_turn(session_id: int, user_text: str, attachment_ids: list[int] | None = None,
                   excluded: list[str] | None = None, hidden: bool = False) -> AsyncIterator[dict[str, Any]]:
    """Persist the user message, run the Lead, and stream events to the caller.

    The turn runs as a background task: if the caller disconnects (the user leaves the
    page), it still finishes and is saved. ACTIVE_SESSIONS tells the UI it is running.
    """
    if session_id in ACTIVE_SESSIONS:
        raise TurnInProgress(f"Session {session_id} is already working on a question.")
    ACTIVE_SESSIONS.add(session_id)
    try:
        prepared = _prepare_turn(session_id, user_text, attachment_ids, hidden, excluded or [])
    except Exception:
        ACTIVE_SESSIONS.discard(session_id)
        raise
    async for event in _run_prepared(session_id, user_text, *prepared):
        yield event


def _pop_stage(session_id: int) -> dict[str, Any] | None:
    """Take the next queued stage and make its model the next turn's model."""
    with Session(engine) as db:
        chat = db.get(ChatSession, session_id)
        if chat is None or not chat.queued_turns:
            return None
        stage, *rest = chat.queued_turns
        chat.queued_turns = rest or None
        chat.next_turn_model_tool_id = stage.get("model_tool_id")
        chat.next_turn_tool_scope = stage.get("tool_scope") or None
        chat.next_turn_note = stage.get("note") or None
        chat.next_turn_effort = stage.get("effort") or None
        db.add(chat)
        db.commit()
        return stage


def _clear_stages(session_id: int) -> None:
    with Session(engine) as db:
        chat = db.get(ChatSession, session_id)
        if chat is not None and chat.queued_turns:
            chat.queued_turns = None
            db.add(chat)
            db.commit()


def _usable(t: Tool | None) -> bool:
    return t is not None and t.kind == "model" and t.enabled and model_available(t.config)


def _lead_choice(chat: ChatSession, lead: Role, tools: dict[int, Tool], override: int | None = None,
                 effort: str | None = None) -> tuple[Tool | None, str | None]:
    """This turn's model + effort choice: this turn's (a skill's run, or a model picked for it), else the
    session's (the Research model picker), else the Lead's (Team). A chosen model that is gone or has no
    vendor key falls back to the Lead's choice. The effort may be "auto"."""
    t = tools.get(override) if override else None
    if _usable(t):
        return t, effort
    t = tools.get(chat.lead_model_tool_id) if chat.lead_model_tool_id else None
    if _usable(t):
        return t, chat.lead_effort
    return (tools.get(lead.model_tool_id) if lead.model_tool_id else None), lead.effort


def _lead_model_for(chat: ChatSession, lead: Role, tools: dict[int, Tool], override: int | None = None,
                    effort: str | None = None) -> ModelConfig:
    """The Lead's run config for this turn (Auto counts as the model's default level)."""
    if mock_mode():
        return MOCK_MODEL
    t, level = _lead_choice(chat, lead, tools, override, effort)
    return _config_for(t, None if level == AUTO else level)


def apply_scope(scope: list[int] | None, lead: Role, specialists: list[Role],
                tools: dict[int, Tool]) -> tuple[Role, list[Role]]:
    """Limit a session to a set of data sources (e.g. a scanner's). Works on copies, so role
    settings are never changed. Specialists left with no sources aren't offered to the Lead."""
    if not scope:
        return lead, specialists
    allowed = set(scope)

    def scoped(r: Role) -> Role:
        copy = Role.model_validate(r.model_dump())
        copy.tool_ids = [i for i in r.tool_ids if i in allowed]
        return copy

    names = ", ".join(tools[i].name for i in scope if i in tools)
    lead = scoped(lead)
    specialists = [s for s in map(scoped, specialists) if s.tool_ids]
    # A chosen source no specialist has is given to the Lead, so it still gets used.
    held = {i for s in specialists for i in s.tool_ids} | set(lead.tool_ids)
    lead.tool_ids += [i for i in scope if i not in held and i in tools and tools[i].kind != "model"]
    lead.system_prompt += (f"\n\nThis session is limited to these data sources: {names}. Work from them and the "
                           "information already in the conversation.")
    return lead, specialists


def _turn_note(note: str | None, excluded: list[str]) -> str:
    """The system note that follows a question: the current time, plus instructions for this turn only."""
    parts = [f"Current date and time: {market_clock()}"]
    if note:
        parts.append(note)
    if excluded:
        parts.append("These data sources are unavailable for this question; the user chose to continue without them: "
                     + "; ".join(excluded) + ". Where that limits the answer, say so briefly.")
    return "\n\n".join(parts)


def _turn_effort(history: list[dict[str, Any]], model: ModelConfig, base: str | None) -> tuple[ModelConfig, str | None]:
    """How this turn's effort is applied, and the effort-change message to store before the question.

    On Claude models with per-message effort, the top-level effort stays at the session's base level
    (so the cached conversation stays valid) and a change is a message in the conversation, kept there
    for good. Other models take this turn's effort at the top level (a change re-reads the conversation
    uncached)."""
    from dataclasses import replace

    if mock_mode() or model.provider != "anthropic" or not supports_message_effort(model.model_id):
        return model, None
    default = default_effort(model.model_id)
    current = next((lv for m in reversed(history) if m["role"] == "system"
                    and (lv := effort_change(m["content"])) is not None), None) or base or default
    wanted = model.effort or default
    return replace(model, effort=base, message_effort=wanted), (wanted if wanted != current else None)


def _prepare_turn(session_id: int, user_text: str, attachment_ids: list[int] | None = None, hidden: bool = False,
                  excluded: list[str] | None = None):
    # expire_on_commit=False: roles/tools are used after this block closes.
    with Session(engine, expire_on_commit=False) as db:
        chat = db.get(ChatSession, session_id)
        if chat is None:
            raise ValueError(f"No session {session_id}")
        tools = {t.id: t for t in db.exec(select(Tool)).all()}
        roles = db.exec(select(Role).where(Role.enabled == True)).all()  # noqa: E712
        # Each member gets its data categories' sources, in each category's priority order.
        from app.data_categories import Resolver, with_sources
        resolver = Resolver(db)
        roles = [with_sources(r, resolver) for r in roles]
        lead = next((r for r in roles if r.is_lead), None)
        if lead is None:
            raise ValueError("No enabled Lead Analyst: enable one in Team (Profile menu → Team)")
        specialists = [r for r in roles if not r.is_lead]
        # A skill's data sources apply to its own run only; follow-ups use the full team.
        lead, specialists = apply_scope(chat.next_turn_tool_scope or chat.tool_scope, lead, specialists, tools)
        history = [{"role": m.role, "content": expand_refs(db, m.content)} for m in
                   db.exec(select(Message).where(Message.session_id == session_id, Message.role != "notice")
                           .order_by(Message.id)).all()]

        atts = []
        if attachment_ids:
            atts = db.exec(select(Attachment).where(Attachment.id.in_(attachment_ids))).all()
            bad = [a.id for a in atts if a.session_id != session_id or a.message_id is not None]
            if bad or len(atts) != len(set(attachment_ids)):
                raise ValueError("Some attachments are missing, already sent, or belong to another session.")
        # Documents go before the question (Claude reads them first). Stored as references
        # so files stay on disk instead of being copied into every saved message.
        user_content = [{"type": "attachment_ref", "attachment_id": a.id, "filename": a.filename} for a in atts]
        user_content.append({"type": "text", "text": user_text})

        # This turn's model + effort: a skill's run (or a model picked for it) runs just its first answer;
        # later turns use the session's choice, else the Lead's. Auto picks this question's level.
        turn_model, chat.next_turn_model_tool_id = chat.next_turn_model_tool_id, None
        turn_effort, chat.next_turn_effort = chat.next_turn_effort, None
        if mock_mode():
            lead_model, effort_msg = MOCK_MODEL, None
        else:
            choice, level = _lead_choice(chat, lead, tools, turn_model, turn_effort)
            if level == AUTO:
                level, why = auto_effort(user_text, len(atts), follow_up=any(m["role"] == "assistant" for m in history))
                log.info("Session %s: Auto effort %s (%s)", session_id, level, why)
            # The top level stays at the model's own default level, so the cached conversation stays valid
            # from turn to turn; the chosen level is a message in the conversation (see _turn_effort).
            lead_model, effort_msg = _turn_effort(history, _config_for(choice, level), _config_for(choice, None).effort)
            # The final analysis: raised once specialists have reported (Team → Lead → Final analysis effort).
            if lead.final_effort and choice is not None:
                from dataclasses import replace

                from app.llm.tiers import resolve
                planning = lead_model.message_effort or lead_model.effort or None
                raise_to = final_level(resolve(choice.config), planning, lead.final_effort)
                if raise_to:
                    lead_model = replace(lead_model, final_effort=raise_to)
        added: list[dict[str, Any]] = []
        if effort_msg:  # before the question: it applies from this turn on
            content = [{"type": EFFORT_CHANGE, "effort": effort_msg}]
            db.add(Message(session_id=session_id, role="system", content=content, visible=False))
            added.append({"role": "system", "content": content})

        msg = Message(session_id=session_id, role="user", content=user_content, visible=not hidden)
        db.add(msg)
        db.flush()
        for a in atts:
            a.message_id = msg.id
            db.add(a)
        if chat.title == "New research":
            first = user_text.strip().splitlines()[0][:80] if user_text.strip() else ""
            chat.title = first or (atts[0].filename if atts else chat.title)
        chat.updated_at = now()
        chat.next_turn_tool_scope = None
        note, chat.next_turn_note = chat.next_turn_note, None
        # After the question: the time and this turn's instructions, as a system message, stored so the
        # conversation the API saw stays the same on later turns (and cached).
        turn_note = [{"type": "text", "text": _turn_note(note, excluded or [])}]
        db.add(Message(session_id=session_id, role="system", content=turn_note, visible=False))
        db.add(chat)
        db.commit()
        current = expand_refs(db, user_content)

    messages = (repair_history(history) + added + [{"role": "user", "content": current}]
                + [{"role": "system", "content": turn_note}])
    return tools, lead, specialists, messages, lead_model


async def _run_prepared(session_id: int, user_text: str, tools: dict[int, Tool], lead: Role,
                        specialists: list[Role], messages: list[dict[str, Any]],
                        lead_model: ModelConfig) -> AsyncIterator[dict[str, Any]]:
    """Run the Lead for this turn, then any queued follow-on stages (e.g. a skill evaluating a
    scanner's analysis), each with its own model. All in one background task and one stream."""
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    turn: dict[str, Any] = {"run_id": None, "model": lead_model, "partial": ""}

    async def emit(event: dict[str, Any]) -> None:
        if event.get("type") == "text" and event.get("source") == "lead":
            turn["partial"] += event["text"]  # the answer so far, kept as a notice if the user stops
        elif event.get("type") == "tool_call" and event.get("source") == "lead":
            turn["partial"] = ""  # text before a tool call is an interim note, not the answer
        await queue.put(event)

    def on_message(role: str, content: list, visible: bool, usage: dict | None) -> None:
        with Session(engine) as db:
            db.add(Message(session_id=session_id, role=role, content=content, visible=visible,
                           run_id=turn["run_id"],
                           model=turn["model"].model_id if role == "assistant" else None, usage=usage))
            db.commit()

    async def one_turn(text: str, lead: Role, specialists: list[Role], messages: list[dict[str, Any]],
                       model: ModelConfig) -> bool:
        run_id = _start_run(session_id, lead, text, None, model)
        turn.update(run_id=run_id, model=model, partial="")
        result = None
        try:
            async with Toolbox([tools[i] for i in lead.tool_ids if i in tools]) as toolbox:
                consults: dict[str, int] = {}
                reports: list[tuple[str, str]] = []  # (specialist, report) this question, for run_after_team members
                per_role, max_total, strict = consult_limits(model)
                for spec in specialists:
                    async def run_spec(args: dict, _spec=spec) -> str:
                        consults[_spec.slug] = consults.get(_spec.slug, 0) + 1
                        total = sum(consults.values())
                        if consults[_spec.slug] > per_role or total > max_total:
                            why = (f"you've already consulted the {_spec.name} {per_role} time(s)" if consults[_spec.slug] > per_role
                                   else f"you've reached the limit of {max_total} consults")
                            log.info("Session %s: skipped consult of %s (%s)", session_id, _spec.slug, why)
                            consults[_spec.slug] -= 1
                            return f"Not run: {why} for this question. Use the findings you have and write your answer."
                        q = args.get("question", "")
                        if args.get("context"):
                            q += f"\n\nContext from the Lead:\n{args['context']}"
                        if _spec.run_after_team and reports:
                            # Runs after the others in its step (toolbox.deferred), so it builds on their findings.
                            q += "\n\nFindings from the team for this question:\n\n" + "\n\n".join(
                                f"### {name}\n{text}" for name, text in reports)
                        if strict:
                            q += STRICT_CONCISE
                        report = await consult(_spec, q, session_id, tools, emit, run_id)
                        if strict and len(report) > STRICT_REPORT_CHARS:
                            report = report[:STRICT_REPORT_CHARS] + "\n…[trimmed: strict team mode]"
                        if not _spec.run_after_team:
                            reports.append((_spec.name, report))
                        return report

                    toolbox.add({
                        "name": safe_name(f"consult_{spec.slug}"),
                        "description": f"Ask the {spec.name}. {spec.description}",
                        "input_schema": {
                            "type": "object",
                            "properties": {
                                "question": {"type": "string", "description": "Specific question or task"},
                                "context": {"type": "string", "description": "Relevant context: tickers, timeframe, findings so far"},
                            },
                            "required": ["question"],
                        },
                    }, run_spec)
                    if spec.run_after_team:
                        toolbox.deferred.add(safe_name(f"consult_{spec.slug}"))
                team = "\n".join(f"- consult_{s.slug}: {s.name}. {s.description}"
                                 + (AFTER_TEAM_NOTE if s.run_after_team else "") for s in specialists) or "(none)"
                # Nothing here changes between turns (the date and per-turn notes follow the question instead).
                system = lead.system_prompt + LEAD_SUFFIX.format(team=team, max_consults=per_role, max_total=max_total)
                if strict:
                    system += STRICT_LEAD_NOTE
                system += "\n\n" + NEXT_STEPS
                result = await run_agent(model=model, system=system, messages=messages, toolbox=toolbox,
                                         emit=emit, on_message=on_message, max_iterations=lead.max_iterations)
            _finish_run(run_id, result)
            if result.error:
                log.error("Session %s, %s on %s: %s", session_id, lead.slug, model.model_id, result.error)
                _record_error(session_id, result.error, model.model_id)
                await emit({"type": "error", "message": result.error})
            await emit({"type": "done", "usage": result.usage})
            return not result.error
        except asyncio.CancelledError:
            _finish_run(run_id, result, error=STOPPED)
            raise
        except Exception as e:
            log.exception("Lead turn failed")
            _finish_run(run_id, result, error=str(e))
            from app.llm.rate_limit import RateLimited
            message = str(e) if isinstance(e, RateLimited) else f"{type(e).__name__}: {e}"
            _record_error(session_id, message, model.model_id)
            await emit({"type": "error", "message": message})
            return False

    async def work() -> None:
        try:
            ok = await one_turn(user_text, lead, specialists, messages, lead_model)
            while ok and (stage := _pop_stage(session_id)) is not None:
                await emit({"type": "stage", "label": stage.get("label", "")})
                _, s_lead, s_specs, s_messages, s_model = _prepare_turn(session_id, stage["text"], None,
                                                                         bool(stage.get("hidden", True)))
                ok = await one_turn(stage["text"], s_lead, s_specs, s_messages, s_model)
            if not ok:
                _clear_stages(session_id)  # don't run later stages on a failed result
        except asyncio.CancelledError:
            # Stopped by the user (stop_turn). Unanswered tool calls are dropped from the history next
            # turn (repair_history); the partial answer is shown in the chat but never sent to the model.
            log.info("Session %s: stopped by the user", session_id)
            _clear_stages(session_id)
            _record_stop(session_id, turn["partial"], turn["model"].model_id)
            queue.put_nowait({"type": "stopped"})
        finally:
            ACTIVE_SESSIONS.discard(session_id)
            _TURN_TASKS.pop(session_id, None)
            queue.put_nowait(None)

    # Keep a reference so the turn finishes (and is saved) even if the client disconnects.
    task = asyncio.create_task(work())
    _running.add(task)
    _TURN_TASKS[session_id] = task
    task.add_done_callback(_running.discard)
    yield {"type": "started"}  # the question is saved and titled: the page can list the session now
    while (event := await queue.get()) is not None:
        yield event
