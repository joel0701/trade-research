/** The Summary on a skill's or scanner's Overview: how it works and what it returns, in plain
 * language. It can be generated (for a skill, optionally from a Research conversation, which is
 * usually where the approach was worked out), edited, and saved with the item. */
import { useEffect, useState } from "react";
import { api, Json } from "./api";
import { Markdown } from "./DataTable";
import { errorText } from "./TwoPane";

export default function SummaryCard({ kind, item, onSave }: {
  kind: "skill" | "scanner"; item: Json; onSave: (summary: string) => Promise<unknown>;
}) {
  const [editing, setEditing] = useState<string | null>(null);  // text being edited (or reviewed after generating)
  const [preview, setPreview] = useState(false);
  const [asking, setAsking] = useState(false);  // the "generate from…" choice is open (skills)
  const [sessions, setSessions] = useState<Json[]>([]);
  const [sessionId, setSessionId] = useState<number | null>(item.source_session_id ?? null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  useEffect(() => { setEditing(null); setAsking(false); setError(""); setNote(""); setSessionId(item.source_session_id ?? null); },
            [item.id]);

  async function openGenerate() {
    setError("");
    if (kind === "scanner") return generate();
    setAsking(true);
    try { setSessions(await api.get("/sessions")); } catch { /* the list is optional */ }
  }

  async function generate() {
    setBusy(true); setError(""); setAsking(false);
    try {
      const r = kind === "skill"
        ? await api.post(`/skills/${item.id}/summary`, { session_id: sessionId })
        : await api.post(`/screeners/${item.id}/summary`);
      setEditing(r.summary); setPreview(true);
      setNote(`Drafted with ${r.drafted_with}. Review it, edit if needed, then save.`);
    } catch (e: any) { setError(errorText(e)); } finally { setBusy(false); }
  }

  async function save() {
    if (editing == null) return;
    setBusy(true); setError("");
    try { await onSave(editing.trim()); setEditing(null); setNote(""); }
    catch (e: any) { setError(errorText(e)); } finally { setBusy(false); }
  }

  const has = !!(item.summary ?? "").trim();
  return (
    <section className="card summary-card">
      <div className="summary-head">
        <h3>Summary</h3>
        {editing == null && (
          <span className="inline">
            <button onClick={openGenerate} disabled={!item.id || busy}
                    title={!item.id ? `Save the ${kind} first` : "Draft a summary with an AI model (a few cents at most)"}>
              {busy ? "Generating…" : has ? "Regenerate" : "Generate"}
            </button>
            <button onClick={() => { setEditing(item.summary ?? ""); setPreview(false); setNote(""); }} disabled={!item.id}>
              {has ? "Edit" : "Write"}
            </button>
          </span>
        )}
      </div>

      {asking && (
        <div className="summary-ask">
          <label>Draw the approach from a Research conversation <span className="muted small">· optional, but gives the
            most detail (weighting, criteria, output) when the skill came from one</span></label>
          <select value={sessionId ?? ""} onChange={(e) => setSessionId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">None: from the skill's prompt and settings only</option>
            {sessions.map((s) => <option key={s.id} value={s.id}>{s.title}{s.id === item.source_session_id ? " (saved from)" : ""}</option>)}
          </select>
          <div className="actions">
            <button className="primary" onClick={generate} disabled={busy}>{busy ? "Generating…" : "Generate"}</button>
            <button onClick={() => setAsking(false)}>Cancel</button>
          </div>
        </div>
      )}

      {editing != null ? (
        <>
          {note && <p className="muted small">{note}</p>}
          <div className="tabs small-tabs" role="tablist">
            <button role="tab" aria-selected={!preview} className={!preview ? "active" : ""} onClick={() => setPreview(false)}>Edit</button>
            <button role="tab" aria-selected={preview} className={preview ? "active" : ""} onClick={() => setPreview(true)}>Preview</button>
          </div>
          {preview
            ? <div className="summary-body"><Markdown plain text={editing || "_Empty_"} /></div>
            : <textarea rows={16} value={editing} onChange={(e) => setEditing(e.target.value)}
                        placeholder={"## What it does\n…\n\n## How it evaluates\n…\n\n## What you get back\n…"} />}
          <div className="actions">
            <button className="primary" onClick={save} disabled={busy}>{busy ? "Saving…" : "Save summary"}</button>
            <button onClick={() => { setEditing(null); setNote(""); }}>Cancel</button>
            <span className="muted small">Saving also saves any changes on the Config tab.</span>
          </div>
        </>
      ) : has ? (
        <div className="summary-body"><Markdown plain text={item.summary} /></div>
      ) : !asking && (
        <p className="muted">{item.id
          ? `No summary yet. Generate one to see how this ${kind} ${kind === "skill" ? "evaluates and what it returns" : "finds stocks and what the results show"}, or write your own.`
          : `Save the ${kind} (Config tab) to add a summary.`}</p>
      )}
      {error && <p className="error small">{error}</p>}
    </section>
  );
}

/** Overview / Config tabs for the Skills and Scanners pages (remembered per page). */
export function useDetailTab(key: string): ["overview" | "config", (t: "overview" | "config") => void] {
  const [tab, setTab] = useState<"overview" | "config">(() => {
    try { return localStorage.getItem(key) === "config" ? "config" : "overview"; } catch { return "overview"; }
  });
  const change = (t: "overview" | "config") => { setTab(t); try { localStorage.setItem(key, t); } catch { /* ignore */ } };
  return [tab, change];
}

export function DetailTabs({ tab, onChange }: { tab: "overview" | "config"; onChange: (t: "overview" | "config") => void }) {
  return (
    <div className="tabs detail-tabs" role="tablist">
      {(["overview", "config"] as const).map((t) => (
        <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "active" : ""} onClick={() => onChange(t)}>
          {t === "overview" ? "Overview" : "Config"}
        </button>
      ))}
    </div>
  );
}
