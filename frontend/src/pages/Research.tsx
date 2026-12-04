import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { Markdown } from "../DataTable";
import { api, AttachmentInfo, Json, sendMessage, StreamEvent, UnavailableReport } from "../api";
import UnavailablePrompt from "../UnavailablePrompt";
import SourcesNotice from "../SourcesNotice";
import Composer, { Draft, ModelTool } from "../Composer";
import { FileIcon, Radar, Sparkles } from "../icons";
import Trace, { parseTime, Run, setPriceTable } from "../Trace";
import AnswerFooter from "../AnswerFooter";
import NextSteps, { splitNextSteps } from "../NextSteps";
import SkillDraftDialog from "../SkillDraftDialog";
import Timeline from "../Timeline";
import ProfileCard from "../ProfileCard";
import { ResizeHandle, usePanelWidth } from "../Resizable";
import { Choice, NO_CHOICE } from "../ModelChoice";

/** A session's own model choice (null: it follows the Lead Analyst's). */
const sessionChoice = (s: any): Choice | null =>
  s.lead_model_tool_id ? { id: s.lead_model_tool_id, effort: s.lead_effort ?? null } : null;
const choiceBody = (c: Choice | null) => ({ lead_model_tool_id: c?.id ?? null, lead_effort: c?.effort ?? null });
import SessionList, { SessionRow } from "../SessionList";

type ChatMsg = { id?: number; role: "user" | "assistant" | "notice"; text: string; notice?: Json; thinking?: string; run_id?: number | null;
                attachments?: AttachmentInfo[]; model?: string | null; feedback?: string | null; created_at?: string };

/** Everything shown for one session. Each session has its own, so a turn running in one session
 * only ever draws into that session, and coming back to a session shows exactly its own state
 * (a live answer included), never what was on screen a moment ago. */
type SessionView = {
  messages: ChatMsg[];
  loaded: boolean;    // its messages have been fetched (or it's known to be empty)
  busy: boolean;      // a turn is in progress, whether this page started it or it was started earlier
  liveText: boolean;  // the answer is streaming in right now
  waitNote: { message: string; until: number } | null;  // rate-limited: retrying soon
  runs: Run[];        // the trace
  model: Choice | null;  // the session's Lead model and effort (null = the Lead's default)
  runKind: "skill" | "scanner" | null;  // session started by a skill or scanner
  runName: string;
  trashed: boolean;   // deleted: it's in Tools → Trash (opened from an old link)
};
const EMPTY_VIEW: SessionView = { messages: [], loaded: false, busy: false, liveText: false, waitNote: null, runs: [],
                                  model: null, runKind: null, runName: "", trashed: false };

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export default function Research() {
  const { id } = useParams();
  const sessionId = id ? Number(id) : null;
  const navigate = useNavigate();
  const location = useLocation();
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [views, setViews] = useState<Record<number, SessionView>>({});
  /** Update one session's view. Stream events and loads always name their own session. */
  function patchView(sid: number, change: Partial<SessionView> | ((v: SessionView) => Partial<SessionView>)) {
    setViews((all) => {
      const v = all[sid] ?? EMPTY_VIEW;
      return { ...all, [sid]: { ...v, ...(typeof change === "function" ? change(v) : change) } };
    });
  }
  const view = sessionId != null ? views[sessionId] ?? EMPTY_VIEW : EMPTY_VIEW;
  const { messages, runKind, runName, runs, busy, liveText, waitNote } = view;
  const [models, setModels] = useState<ModelTool[]>([]);
  const [draftingSkill, setDraftingSkill] = useState(false);
  // A question held back because some data sources are unavailable (see UnavailablePrompt).
  const [pendingConfirm, setPendingConfirm] = useState<
    { text: string; attachments: AttachmentInfo[]; report: UnavailableReport; hidden?: boolean } | null>(null);
  // Text to put in the box (a picked suggestion, or a question put back after Cancel), for the
  // session it belongs to only.
  const [restore, setRestore] = useState<{ text: string; nonce: number; sid: number | null } | undefined>();
  // A fresh box for each session you open, so text typed or picked in one never shows in another.
  // The box that just created this session (e.g. by attaching a file) keeps its text.
  const [boxKey, setBoxKey] = useState(0);
  const createdHere = useRef<number | null>(null);
  // Unsent drafts per session ("new" for a chat not created yet), so switching sessions never
  // loses what you typed. Text is also kept in the browser, so it survives a reload.
  const drafts = useRef<Record<string, Draft>>({});
  const draftKey = (sid: number | null) => (sid == null ? "new" : String(sid));
  function draftFor(sid: number | null): Draft | undefined {
    const k = draftKey(sid);
    if (drafts.current[k]) return drafts.current[k];
    try {
      const text = localStorage.getItem(`draft:${k}`);
      if (text) return { text, files: [] };
    } catch { /* storage unavailable */ }
    return undefined;
  }
  function saveDraft(sid: number | null, d: Draft) {
    const k = draftKey(sid);
    if (!d.text && !d.files.length) delete drafts.current[k]; else drafts.current[k] = d;
    try {
      if (d.text) localStorage.setItem(`draft:${k}`, d.text); else localStorage.removeItem(`draft:${k}`);
    } catch { /* storage unavailable */ }
  }
  const left = usePanelWidth("panel.sidebar", 260, 180, 480);
  const right = usePanelWidth("panel.trace", 420, 280, 820);
  const [skills, setSkills] = useState<Json[]>([]);
  const [defaultModel, setDefaultModel] = useState<Choice>(NO_CHOICE);     // the Lead role's model and effort
  const [pendingModel, setPendingModel] = useState<Choice | null>(null);   // chosen before a session exists
  const sessionModel = sessionId == null ? pendingModel : view.model;       // what the picker shows
  const [now, setNow] = useState(Date.now());
  const [error, setError] = useState("");
  const [stopping, setStopping] = useState<number | null>(null);  // the session a stop was asked for
  const viewing = useRef<number | null>(sessionId);
  viewing.current = sessionId;
  const [focusRunId, setFocusRunId] = useState<number | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const answerRef = useRef<HTMLDivElement>(null);
  const autoSent = useRef<number | null>(null);
  const streaming = useRef(new Set<number>()); // sessions this page is streaming right now
  const [showTrace, setShowTrace] = useState(() => {
    try { return localStorage.getItem("showTrace") !== "0"; } catch { return true; } // open by default
  });
  const [roleNames, setRoleNames] = useState<Record<string, string>>({});
  useEffect(() => {
    api.get("/team").then((rs) => {
      setRoleNames(Object.fromEntries(rs.map((r: any) => [r.slug, r.name])));
      const lead = rs.find((r: any) => r.is_lead);
      setDefaultModel({ id: lead?.model_tool_id ?? null, effort: lead?.effort ?? null });
    }).catch(() => { /* names fall back to slugs */ });
    api.get("/models").then((ms) => { setPriceTable(ms); setModels(ms); }).catch(() => {});
    api.get("/skills").then((ss) => setSkills(ss.filter((x: any) => x.enabled))).catch(() => {});
  }, []);
  function toggleTrace(v: boolean) {
    setShowTrace(v);
    try { localStorage.setItem("showTrace", v ? "1" : "0"); } catch { /* storage unavailable */ }
  }

  const loadSessions = () => api.get<SessionRow[]>("/sessions").then(setSessions)
    .catch((e) => setError(e.message));
  const loadRuns = (sid: number) => api.get<Run[]>(`/sessions/${sid}/runs`)
    .then((rs) => patchView(sid, { runs: rs })).catch(() => {});
  useEffect(() => { loadSessions(); }, []);

  // While a turn runs: refresh the trace, tick the clock, and notice when it finishes.
  // This works whether or not this page is the one streaming the answer.
  useEffect(() => {
    if (!busy || sessionId == null) return;
    const sid = sessionId;
    let checks = 0;
    const t = setInterval(async () => {
      setNow(Date.now());
      loadRuns(sid);
      if (++checks % 2) return; // check the session itself every 2s
      if (streaming.current.has(sid)) return; // this page's stream reports the end itself
      try {
        const s = await api.get(`/sessions/${sid}`);
        if (!s.running && !streaming.current.has(sid)) {
          patchView(sid, { messages: s.messages, model: sessionChoice(s), busy: false, liveText: false,
                           waitNote: null });
          loadRuns(sid);
          loadSessions();
          if (viewing.current === sid) showLatestAnswer();
        }
      } catch { /* keep polling */ }
    }, 1000);
    return () => clearInterval(t);
  }, [busy, sessionId]);

  // Keep the sidebar's "working" indicators current while any session is running.
  const anyRunning = sessions.some((s) => s.running);
  useEffect(() => {
    if (!anyRunning) return;
    const t = setInterval(loadSessions, 3000);
    return () => clearInterval(t);
  }, [anyRunning]);

  // Scrolling happens after React has drawn the change it's about (a question just sent, an answer
  // starting), so it measures the new content. Scrolling in the next animation frame could run
  // before that, leaving the view where it was.
  const [scrollTo, setScrollTo] = useState<{ to: "answer" | "bottom"; n: number } | null>(null);
  useEffect(() => {
    if (!scrollTo) return;
    if (scrollTo.to === "answer" && answerRef.current) answerRef.current.scrollIntoView({ block: "start", behavior: "smooth" });
    else scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
  }, [scrollTo]);
  // While a question is being researched (before its answer starts streaming), keep the end of the
  // chat in view: the question, the Lead's notes and the "Researching…" status, as they change.
  // Stops when you scroll yourself, so it never fights you.
  const pinBottom = useRef(false);
  useEffect(() => {
    if (busy && !liveText && pinBottom.current) {
      const el = scroller.current;
      if (el) el.scrollTo({ top: el.scrollHeight });
    }
  }, [messages, busy, liveText, runs]);
  const userScrolled = () => { pinBottom.current = false; };
  /** Scroll so the top of the latest answer is visible (not the bottom of it). */
  const showLatestAnswer = () => setScrollTo((r) => ({ to: "answer", n: (r?.n ?? 0) + 1 }));
  /** Scroll to the end: the question just sent and the "Researching…" status. */
  const showBottom = () => { pinBottom.current = true; setScrollTo((r) => ({ to: "bottom", n: (r?.n ?? 0) + 1 })); };

  useEffect(() => {
    setError(""); setFocusRunId(null); setPendingConfirm(null); pinBottom.current = false;
    setRestore((r) => (r && r.sid === sessionId ? r : undefined));
    if (sessionId == null || createdHere.current !== sessionId) setBoxKey((k) => k + 1);
    if (sessionId == null) return;
    try { localStorage.setItem("lastSession", String(sessionId)); } catch { /* storage unavailable */ }
    loadRuns(sessionId);
    // Only the latest load may update the screen. React runs this effect twice in
    // development, and a slow, stale load used to wipe a prompt that had just been sent.
    let cancelled = false;
    api.get(`/sessions/${sessionId}`).then((s) => {
      if (cancelled) return;
      // A session this page is streaming keeps its live messages (the saved ones lag behind).
      const live = streaming.current.has(sessionId);
      patchView(sessionId, {
        loaded: true, trashed: !!s.deleted_at, runKind: s.run_kind ?? null, runName: s.run_name ?? "", model: sessionChoice(s),
        ...(live ? {} : { messages: s.messages, busy: !!s.running, ...(s.running ? {} : { liveText: false, waitNote: null }) }),
      });
      if (viewing.current !== sessionId) return;
      const held = s.pending_confirm;  // a question awaiting the unavailable-sources decision
      setPendingConfirm(held ? { text: held.text, attachments: held.attachments ?? [], report: held.report,
                                 hidden: !!held.hidden } : null);
      showLatestAnswer();
      // Skills and scanners open a new session with a prompt to send right away. Scanner sessions
      // already show the run and its results; their prompt is hidden and starts the Lead's analysis.
      const auto = (location.state as any)?.autoSend as string | undefined;
      const hidden = !!(location.state as any)?.hidden;
      if (auto && (s.messages.length === 0 || hidden) && !s.running && autoSent.current !== sessionId) {
        autoSent.current = sessionId;
        navigate(location.pathname, { replace: true, state: null });
        send(auto, sessionId, [], { hidden });
      }
    }).catch((e) => { if (!cancelled) setError(e.message); });
    return () => { cancelled = true; };
  }, [sessionId]);

  async function send(text: string, sid: number | null = sessionId, attachments: AttachmentInfo[] = [],
                      confirm: { proceed?: string; remember?: boolean; hidden?: boolean } = {}) {
    if (!text.trim() && !attachments.length) return;
    if (sid != null && (streaming.current.has(sid) || views[sid]?.busy)) return;
    setError(""); setFocusRunId(null); setPendingConfirm(null); setRestore(undefined);
    try {
      if (sid == null) {
        const s = await api.post("/sessions", choiceBody(sessionModel));
        setPendingModel(null);  // used for this session; the next new chat starts on the default model
        navigate(`/research/${s.id}`, { state: { autoSend: text } });
        return; // the effect for the new session sends it
      }
      const target = sid;
      // Everything below draws into this session's own view, whichever session is on screen.
      const here = () => viewing.current === target;
      streaming.current.add(target);
      setNow(Date.now());
      patchView(target, (v) => ({ busy: true, liveText: false, waitNote: null,
                                  messages: confirm.hidden ? v.messages : [...v.messages, { role: "user", text, attachments }] }));
      showBottom();

      let startNewAnswer = true; // the Lead's text before a tool call is an interim note: replace it
      let keepPrevious = false;  // a new stage started: the previous stage's answer stays
      let scrolledToAnswer = false;
      let needsConfirm = false;
      let listed = false;  // the question is saved (and titled) once the stream starts: list it now
      await sendMessage(target, text, (e: StreamEvent) => {
        if (!listed) {  // the question is saved: list the session, and show the model it's using
          listed = true; loadSessions();
          api.get(`/sessions/${target}`).then((x) => patchView(target, { model: sessionChoice(x) }))
            .catch(() => {});
        }
        if (e.type === "confirm_needed") {
          // Some data sources are down: the question wasn't run. Ask the user first. (It's saved
          // on the server too, so a session you come back to asks again.)
          needsConfirm = true;
          const { type: _t, ...report } = e;
          if (here()) setPendingConfirm({ text, attachments, report, hidden: confirm.hidden });
          if (!confirm.hidden) patchView(target, (v) => ({
            messages: v.messages[v.messages.length - 1]?.role === "user" ? v.messages.slice(0, -1) : v.messages }));
          return;
        }
        if ((e.type === "text" || e.type === "thinking") && e.source === "lead") {
          const begin = startNewAnswer, keep = keepPrevious;  // decided here, so the update below is pure
          if (begin) { startNewAnswer = false; keepPrevious = false; }
          patchView(target, (v) => {
            const copy = [...v.messages];
            if (begin) {
              if (!keep && copy[copy.length - 1]?.role === "assistant") copy.pop();
              copy.push({ role: "assistant", text: "", thinking: "" });
            }
            const last = { ...copy[copy.length - 1] };
            if (e.type === "text") last.text += e.text; else last.thinking = (last.thinking ?? "") + e.text;
            copy[copy.length - 1] = last;
            return e.type === "text" ? { messages: copy, liveText: true } : { messages: copy };
          });
          if (e.type === "text" && !scrolledToAnswer && here()) { scrolledToAnswer = true; showLatestAnswer(); }
        } else if (e.type === "tool_call" && e.source === "lead") {
          startNewAnswer = true;
          scrolledToAnswer = false;
          patchView(target, { liveText: false });
        } else if (e.type === "stage") {
          startNewAnswer = true; keepPrevious = true; scrolledToAnswer = false;
          patchView(target, { liveText: false });
          loadRuns(target);  // the finished stage's footer (model, cost) can show
        } else if (e.type === "error") {
          // Saved in the chat as a notice (shown when the session reloads below); the banner covers
          // the moment until then.
          if (here()) setError(e.message);
        } else if (e.type === "waiting") {
          patchView(target, { waitNote: { message: e.message, until: Date.now() + e.seconds * 1000 } });
        }
      }, attachments.map((a) => a.id), confirm);
      streaming.current.delete(target);
      if (needsConfirm) {
        patchView(target, { busy: false });
        if (here()) showBottom();
        return;
      }
      loadSessions();
      // Reload from the server so the view matches exactly what was saved.
      const s = await api.get(`/sessions/${target}`);
      patchView(target, { messages: s.messages, model: sessionChoice(s), busy: !!s.running,
                          liveText: false, waitNote: null });
      await loadRuns(target);
    } catch (err: any) {
      if (sid != null) {
        streaming.current.delete(sid);
        patchView(sid, { busy: false, liveText: false });
      }
      if (viewing.current === sid) setError(String(err.message ?? err));
    }
  }

  /** Stop the question this session is researching. What finished is kept; the stream (or the poll
   *  above, if another page started the turn) reports the end and reloads the session. */
  async function stop(sid: number | null) {
    if (sid == null) return;
    setStopping(sid);
    try { await api.post(`/sessions/${sid}/stop`); } catch (e: any) { setError(e.message); setStopping(null); }
  }
  useEffect(() => { if (!busy && stopping === sessionId) setStopping(null); }, [busy, sessionId, stopping]);

  function onDeleted(sid: number) {
    try { if (localStorage.getItem("lastSession") === String(sid)) localStorage.removeItem("lastSession"); } catch { /* ignore */ }
    if (sid === sessionId) navigate("/research");
    loadSessions();
  }

  async function changeModel(c: Choice | null) {
    if (sessionId == null) { setPendingModel(c); return; }
    patchView(sessionId, { model: c });
    try { await api.patch(`/sessions/${sessionId}`, { lead_model_tool_id: c?.id ?? null, lead_effort: c?.effort ?? null }); }
    catch (e: any) { setError(e.message); }
  }

  /** Uploads need a session: create one (with the chosen model) on the first attachment. */
  async function ensureSession(): Promise<number> {
    if (viewing.current != null) return viewing.current;
    const s = await api.post("/sessions", choiceBody(sessionModel));
    setPendingModel(null);  // used for this session; the next new chat starts on the default model
    viewing.current = s.id;
    patchView(s.id, { loaded: true });  // known to be empty: the box stays at the top (and keeps what you typed)
    createdHere.current = s.id;
    saveDraft(s.id, drafts.current.new ?? { text: "", files: [] });  // the new chat's draft is now this session's
    saveDraft(null, { text: "", files: [] });
    navigate(`/research/${s.id}`);
    loadSessions();
    return s.id;
  }

  async function runSkill(skill: Json, params: Record<string, string>) {
    // An explicit choice in the composer wins; otherwise the skill's own default applies.
    const r = await api.post(`/skills/${skill.id}/run`, { params, ...choiceBody(sessionModel) });
    navigate(`/research/${r.session_id}`, { state: { autoSend: r.prompt, hidden: !!r.hidden } });
  }

  async function forkAt(messageId: number) {
    if (sessionId == null) return;
    try {
      const f = await api.post(`/sessions/${sessionId}/fork`, { message_id: messageId });
      await loadSessions();
      navigate(`/research/${f.id}`);
    } catch (e: any) { setError(e.message); }
  }

  const reloadSkills = () => api.get("/skills").then((ss) => setSkills(ss.filter((x: any) => x.enabled))).catch(() => {});

  function viewInTrace(runId: number) {
    toggleTrace(true);
    setFocusRunId(runId);
  }

  // Skill and scanner sessions start with a generated prompt: shown as a run card, not as your message.
  const runPromptIndex = runKind ? messages.findIndex((m) => m.role === "user") : -1;
  // The first suggested next step of the latest answer, if nothing has been asked since: shown as
  // grey text in the empty box (Tab fills it in).
  const latest = messages.filter((m) => m.role !== "notice").at(-1);
  const suggestion = latest?.role === "assistant" && !pendingConfirm ? splitNextSteps(latest.text).steps[0] : undefined;
  const lastAssistant = messages.map((m) => m.role).lastIndexOf("assistant");
  // Status comes from the trace, so it is right even after leaving and coming back.
  const leadRun = [...runs].reverse().find((r) => r.parent_run_id == null && r.status === "running");
  const working = leadRun
    ? [...new Set(runs.filter((r) => r.parent_run_id === leadRun.id && r.status === "running")
        .map((r) => roleNames[r.role_slug] ?? r.role_slug))]
    : [];
  const elapsed = leadRun ? Math.max(0, (now - parseTime(leadRun.started_at)) / 1000) : 0;

  // A new chat you started yourself, with nothing asked yet: the box goes at the top. Once a
  // question is sent it moves to the bottom for follow-ups. Skill and scanner sessions send their
  // prompt right away, so they keep it at the bottom (as does a session still loading).
  const fresh = messages.length === 0 && !busy && !view.trashed && !pendingConfirm && !runKind && !(location.state as any)?.autoSend
    && (sessionId == null || view.loaded);
  const composer = (
    <div className={`composer${fresh ? " composer-top" : ""}`}>
      <Composer
        key={boxKey}
        draft={draftFor(sessionId)}
        onDraft={(d) => saveDraft(sessionId, d)}
        placeholder={messages.length ? "Ask a follow up…" : "Ask about the market, a sector or a stock…"}
        busy={busy}
        models={models}
        model={sessionModel}
        defaultModel={defaultModel}
        onModelChange={changeModel}
        ensureSession={ensureSession}
        onSend={(text, atts) => send(text, viewing.current, atts)}
        onStop={() => stop(viewing.current)}
        stopping={stopping != null && stopping === sessionId}
        skills={skills}
        onRunSkill={runSkill}
        restore={restore && restore.sid === sessionId ? restore : undefined}
        suggestion={suggestion}
        onOpenModels={() => api.get("/models").then((ms) => { setPriceTable(ms); setModels(ms); }).catch(() => {})}
      />
    </div>
  );

  return (
    <div className="research">
      <aside className="sidebar" style={{ width: left.width }}>
        <button className="primary" style={{ width: "100%", marginBottom: 8 }} onClick={() => navigate("/research")}>
          + New research
        </button>
        <div className="session-scroll">
          <SessionList sessions={sessions} activeId={sessionId}
                       onOpen={(sid) => navigate(`/research/${sid}`)}
                       onChanged={loadSessions} onDeleted={onDeleted} onError={setError} />
        </div>
        <ProfileCard />
      </aside>
      <ResizeHandle side="left" panel={left} label="Resize session list" />
      <section className="chat">
        <div className="chat-head">
          <span className="title">{sessions.find((s) => s.id === sessionId)?.title ?? "New research"}</span>
          <button onClick={() => toggleTrace(!showTrace)}>{showTrace ? "Hide trace" : "Show trace"}</button>
        </div>
        <Timeline scroller={scroller} items={messages.filter((m) => m.role !== "notice").map((m, i) => ({
          key: String(m.id ?? `live-${messages.indexOf(m)}`), role: m.role as "user" | "assistant", text: m.text, created_at: m.created_at,
          label: models.find((x) => x.config?.model_id === m.model)?.name ?? m.model ?? undefined,
        }))} />
        <div className="messages" ref={scroller} onWheel={userScrolled} onTouchMove={userScrolled}
             onKeyDown={(e) => { if (["PageUp", "ArrowUp", "Home"].includes(e.key)) userScrolled(); }}>
          {fresh && (
            <div className="fresh-start">
              {composer}
              <p className="muted small fresh-hint">Ask about the market, a sector or a stock. The Lead Analyst will consult the
                team as needed. Follow-up questions go in the box at the bottom.</p>
            </div>
          )}
          {messages.map((m, i) => m.role === "notice" ? (
            m.notice?.kind === "error" ? (
              <div key={m.id ?? `notice-${i}`} className="error-notice" role="alert">
                <strong>This question failed{m.notice.model ? ` (${m.notice.model})` : ""}.</strong> {m.notice.message}
                <div className="muted small">Ask again, or pick another model in the model picker.</div>
              </div>
            ) : m.notice?.kind === "stopped" ? (
              <div key={m.id ?? `notice-${i}`} className="msg assistant stopped-notice">
                {m.notice.partial ? <Markdown text={m.notice.partial} /> : null}
                <div className="muted small">■ You stopped this answer{m.notice.partial ? " here" : ""}. The team's work so far
                  is in the trace; ask again to continue.</div>
              </div>
            ) : <SourcesNotice key={m.id ?? `notice-${i}`} notice={m.notice ?? {}} />
          ) : (
            <div key={m.id ?? `live-${i}`} ref={i === lastAssistant ? answerRef : undefined}
                 className={`msg ${m.role}${i === runPromptIndex ? ` run-card run-${runKind} tone-${runKind === "scanner" ? "green" : "blue"}` : ""}`}
                 data-msg-key={String(m.id ?? `live-${i}`)}>
              {i === runPromptIndex && (
                <div className="run-card-head">
                  <span className="cfg-icon">{runKind === "scanner" ? <Radar /> : <Sparkles />}</span>
                  <strong>{runKind === "scanner" ? "Scanner" : "Skill"}</strong>
                  {runName && <span className="run-card-name">{runName}</span>}
                  <span className="muted small">generated from the {runKind === "scanner" ? "scanner's" : "skill's"} settings</span>
                </div>
              )}
              {m.attachments && m.attachments.length > 0 && (
                <div className="chips">
                  {m.attachments.map((a) => (
                    <a key={a.id} className="chip" href={`/api/sessions/${sessionId}/attachments/${a.id}`} target="_blank" rel="noreferrer">
                      <FileIcon /><span className="chip-name">{a.filename}</span>
                    </a>
                  ))}
                </div>
              )}
              {m.thinking && <details><summary>Reasoning</summary><Markdown text={m.thinking} /></details>}
              {(() => {
                const { body, steps } = m.role === "assistant" ? splitNextSteps(m.text) : { body: m.text, steps: [] };
                return (
                  <>
                    <Markdown text={body} />
                    {steps.length > 0 && !(busy && i === lastAssistant) && (
                      <NextSteps steps={steps} onPick={(q) => setRestore({ text: q, nonce: Date.now(), sid: sessionId })}
                                 sessionId={i === lastAssistant && sessionId != null ? sessionId : undefined} />
                    )}
                  </>
                );
              })()}
              {m.role === "assistant" && m.id != null && sessionId != null && !(busy && i === lastAssistant) && (
                <AnswerFooter sessionId={sessionId} message={m} models={models} runs={runs} roleNames={roleNames}
                              onViewTrace={viewInTrace} onSaveSkill={() => setDraftingSkill(true)} onFork={forkAt}
                              onError={setError} />
              )}
            </div>
          ))}
          {busy && (
            <div className="status-line" role="status" aria-live="polite">
              <span className="spinner" aria-hidden="true" />
              <strong>Researching…</strong>
              <span className="muted">
                {liveText ? "Writing the answer" : working.length ? `Consulting ${working.join(", ")}` : "Lead Analyst is planning"}
                {" · "}{clock(elapsed)}
              </span>
              {waitNote && now < waitNote.until && (
                <span className="warn-note">{waitNote.message.replace(/retrying in \d+s/, `retrying in ${Math.ceil((waitNote.until - now) / 1000)}s`)}</span>
              )}
            </div>
          )}
          {pendingConfirm && sessionId != null && (
            <UnavailablePrompt
              question={pendingConfirm.hidden ? "Run the skill on the scanner results above" : pendingConfirm.text}
              report={pendingConfirm.report}
              onContinue={(remember) => send(pendingConfirm.text, sessionId, pendingConfirm.attachments,
                                             { proceed: pendingConfirm.report.fingerprint, remember,
                                               hidden: pendingConfirm.hidden })}
              onCancel={async () => {
                const { text, hidden } = pendingConfirm;
                setPendingConfirm(null);
                if (!hidden) setRestore({ text, nonce: Date.now(), sid: sessionId });  // nothing to restore for a skill's hidden prompt
                try {
                  await api.post(`/sessions/${sessionId}/pending/cancel`);
                  const s = await api.get(`/sessions/${sessionId}`);
                  patchView(sessionId, { messages: s.messages });
                } catch (e: any) { setError(e.message); }
              }} />
          )}
          {error && <div className="msg error">{error}</div>}
        </div>
        {view.trashed ? (
          <div className="trashed-banner" role="status">
            <span>This session is in Trash. Restore it to ask follow-up questions.</span>
            <button className="primary" onClick={async () => {
              if (sessionId == null) return;
              try {
                await api.post("/trash/restore", { ids: [sessionId] });
                patchView(sessionId, { trashed: false });
                loadSessions();
              } catch (e: any) { setError(e.message); }
            }}>Restore</button>
          </div>
        ) : !fresh && composer}
      </section>
      {draftingSkill && sessionId != null && (
        <SkillDraftDialog sessionId={sessionId} models={models} onClose={() => setDraftingSkill(false)} onSaved={reloadSkills} />
      )}
      {showTrace && sessionId != null && (
        <>
          <ResizeHandle side="right" panel={right} label="Resize trace panel" />
          <Trace runs={runs} sessionId={sessionId} roleNames={roleNames} focusRunId={focusRunId} onClose={() => toggleTrace(false)}
                 width={right.width} />
        </>
      )}
    </div>
  );
}
