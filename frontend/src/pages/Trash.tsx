/** Profile menu → Trash: Research sessions deleted from the session list. Review them, restore them, or
 * delete them for good (one at a time or in bulk, by search and age), and see how much of the
 * database they use. */
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, Json } from "../api";
import { Markdown } from "../DataTable";
import { useConfirm } from "../confirm";
import { refreshHeaderStatus } from "../HeaderStatus";
import { useSettings } from "../settings";

type Item = { id: number; title: string; origin: string; created_at: string; updated_at: string; deleted_at: string;
              messages: number; bytes: number; file_bytes: number };
type Usage = { sessions: number; trash_bytes: number; trash_file_bytes: number; db_bytes: number | null; free_bytes: number | null };

export function bytes(n: number | null | undefined): string {
  if (n == null) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(n < 10 * 1024 ? 1 : 0)} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return `${(n / 1024 ** 3).toFixed(2)} GB`;
}

const daysAgo = (iso: string) => Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
const ago = (iso: string) => { const d = daysAgo(iso); return d <= 0 ? "today" : d === 1 ? "1 day ago" : `${d} days ago`; };

export default function Trash({ header }: { header?: React.ReactNode }) {
  const confirm = useConfirm();
  const navigate = useNavigate();
  const { fmt } = useSettings();
  const [items, setItems] = useState<Item[]>([]);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [q, setQ] = useState("");
  const [days, setDays] = useState("");
  const [ageBy, setAgeBy] = useState<"deleted" | "active">("deleted");
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [open, setOpen] = useState<number | null>(null);
  const [preview, setPreview] = useState<Json | null>(null);
  const [working, setWorking] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  async function load() {
    const params = new URLSearchParams({ q, age_by: ageBy });
    if (days.trim() && Number(days) >= 0) params.set("older_than_days", days.trim());
    try {
      const r = await api.get<{ items: Item[]; usage: Usage }>(`/trash?${params}`);
      setItems(r.items); setUsage(r.usage); setError("");
      refreshHeaderStatus();
      // Keep only selections that still match the filters, so a bulk action never touches hidden rows.
      setPicked((p) => new Set([...p].filter((id) => r.items.some((i) => i.id === id))));
    } catch (e: any) { setError(e.message); }
  }
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [q, days, ageBy]);

  useEffect(() => {
    setPreview(null);
    if (open == null) return;
    api.get(`/sessions/${open}`).then(setPreview).catch((e) => setError(e.message));
  }, [open]);

  const shown = useMemo(() => items.reduce((n, i) => n + i.bytes, 0), [items]);
  const selected = items.filter((i) => picked.has(i.id));
  const allPicked = items.length > 0 && selected.length === items.length;
  const toggle = (id: number) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  async function restore(ids: number[]) {
    setWorking(true); setMsg("");
    try {
      const r = await api.post("/trash/restore", { ids });
      setMsg(`Restored ${r.restored} ${r.restored === 1 ? "session" : "sessions"} to Research.`);
      if (open != null && ids.includes(open)) setOpen(null);
      await load();
    } catch (e: any) { setError(e.message); } finally { setWorking(false); }
  }

  async function purge(ids: number[]) {
    const list = items.filter((i) => ids.includes(i.id));
    const size = list.reduce((n, i) => n + i.bytes + i.file_bytes, 0);
    const ok = await confirm({
      title: list.length === 1 ? "Delete this session permanently?" : `Delete ${list.length} sessions permanently?`,
      message: `${list.length === 1 ? `"${list[0].title}"` : `These ${list.length} sessions`}, with ${list.length === 1 ? "its" : "their"} trace and
        attached files (about ${bytes(size)}), will be removed for good. This can't be undone.`,
      confirmLabel: "Delete permanently", danger: true,
    });
    if (!ok) return;
    setWorking(true); setMsg("");
    try {
      const r = await api.post("/trash/purge", { ids });
      setMsg(`Deleted ${r.deleted} ${r.deleted === 1 ? "session" : "sessions"} permanently.`);
      if (open != null && ids.includes(open)) setOpen(null);
      await load();
    } catch (e: any) { setError(e.message); } finally { setWorking(false); }
  }

  async function compact() {
    setWorking(true); setMsg("");
    try {
      const r = await api.post("/trash/compact");
      setUsage(r.usage);
      setMsg("Compacted the database.");
    } catch (e: any) { setError(e.message); } finally { setWorking(false); }
  }

  const pct = usage?.db_bytes ? Math.min(100, (usage.trash_bytes / usage.db_bytes) * 100) : 0;
  const filtering = !!q.trim() || !!days.trim();

  return (
    <div className="page trash-page">
      {header}
      <div className="inline" style={{ justifyContent: "space-between", alignItems: "baseline", margin: "4px 0 8px" }}>
        <h2 style={{ margin: 0 }}>Trash</h2>
        <span className="muted small">Sessions you delete in Research come here. Restore them, or delete them for good.</span>
      </div>

      {usage && (
        <section className="card trash-usage">
          <div className="trash-usage-line">
            <span>
              <strong>{bytes(usage.trash_bytes)}</strong> in Trash
              <span className="muted"> of a {bytes(usage.db_bytes)} database</span>
              {usage.db_bytes ? <span className="muted"> ({pct < 1 && pct > 0 ? "<1" : Math.round(pct)}%)</span> : null}
            </span>
            <span className="muted small">{usage.sessions} {usage.sessions === 1 ? "session" : "sessions"}
              {usage.trash_file_bytes > 0 && <> · plus {bytes(usage.trash_file_bytes)} of attached files on disk</>}</span>
          </div>
          {usage.db_bytes ? (
            <div className="trash-bar" role="img" aria-label={`Trash uses about ${Math.round(pct)}% of the database`}>
              <span style={{ width: `${Math.max(pct, usage.trash_bytes ? 0.5 : 0)}%` }} />
            </div>
          ) : null}
          {!!usage.free_bytes && usage.free_bytes > 64 * 1024 && (
            <div className="trash-usage-line">
              <span className="muted small">{bytes(usage.free_bytes)} of the database file is unused space left by deleted
                data. New data reuses it; compacting gives it back to the disk.</span>
              <button onClick={compact} disabled={working}>Compact database</button>
            </div>
          )}
          <p className="muted small" style={{ margin: "6px 0 0" }}>Sizes are close estimates: the stored text of each
            session's messages and trace.</p>
        </section>
      )}

      <div className="trash-filters">
        <input type="search" placeholder="Search titles and conversation text…" value={q} onChange={(e) => setQ(e.target.value)}
               aria-label="Search Trash" />
        <label className="inline nowrap">
          <select value={ageBy} onChange={(e) => setAgeBy(e.target.value as "deleted" | "active")} aria-label="Age measured by">
            <option value="deleted">Deleted</option>
            <option value="active">Last active</option>
          </select>
          more than
          <input type="number" min={0} placeholder="any" value={days} onChange={(e) => setDays(e.target.value)}
                 style={{ width: 70 }} aria-label="Days" />
          days ago
        </label>
        {filtering && <button className="link" onClick={() => { setQ(""); setDays(""); }}>Clear</button>}
      </div>

      <div className="trash-bulk">
        <label className="inline nowrap">
          <input type="checkbox" checked={allPicked} disabled={!items.length}
                 onChange={() => setPicked(allPicked ? new Set() : new Set(items.map((i) => i.id)))} />
          {selected.length ? `${selected.length} selected` : `Select all ${items.length}${filtering ? " shown" : ""}`}
        </label>
        <span className="muted small">{items.length} {items.length === 1 ? "session" : "sessions"}{filtering ? " match" : ""} · {bytes(shown)}</span>
        <span style={{ flex: 1 }} />
        <button disabled={!selected.length || working} onClick={() => restore(selected.map((i) => i.id))}>Restore</button>
        <button className="danger-btn" disabled={!selected.length || working} onClick={() => purge(selected.map((i) => i.id))}>
          Delete permanently{selected.length ? ` (${selected.length})` : ""}
        </button>
      </div>
      {(msg || error) && <p className={error ? "error small" : "muted small"}>{error || msg}</p>}

      <div className={`trash-layout${open != null ? " with-preview" : ""}`}>
        <div className="trash-list card">
          {items.length === 0 && (
            <p className="muted" style={{ margin: 0 }}>{filtering ? "No sessions in Trash match." : "Trash is empty."}</p>
          )}
          {items.map((i) => (
            <div key={i.id} className={`trash-row${open === i.id ? " active" : ""}`}>
              <input type="checkbox" checked={picked.has(i.id)} onChange={() => toggle(i.id)} aria-label={`Select ${i.title}`} />
              <button className="trash-title" onClick={() => setOpen(open === i.id ? null : i.id)} title="Review this session">
                <span className="trash-name">{i.title}</span>
                <span className="muted small">
                  Deleted {ago(i.deleted_at)} · last active {ago(i.updated_at)} · {i.messages} {i.messages === 1 ? "message" : "messages"} · {bytes(i.bytes + i.file_bytes)}
                </span>
              </button>
              <span className="trash-actions">
                <button onClick={() => restore([i.id])} disabled={working}>Restore</button>
                <button className="danger-btn" onClick={() => purge([i.id])} disabled={working}>Delete</button>
              </span>
            </div>
          ))}
        </div>

        {open != null && (
          <aside className="trash-preview card">
            <div className="inline" style={{ justifyContent: "space-between", marginBottom: 8 }}>
              <strong>{preview?.title ?? "Loading…"}</strong>
              <button className="link" onClick={() => setOpen(null)} aria-label="Close preview">Close</button>
            </div>
            {preview && (
              <>
                <p className="muted small" style={{ marginTop: 0 }}>Started {fmt(preview.created_at)} · deleted {fmt(preview.deleted_at)}</p>
                <div className="inline" style={{ gap: 8, marginBottom: 12 }}>
                  <button className="primary" onClick={async () => { await restore([open]); navigate(`/research/${open}`); }}>
                    Restore and open
                  </button>
                  <button className="danger-btn" onClick={() => purge([open])}>Delete permanently</button>
                </div>
                <div className="trash-transcript">
                  {preview.messages.filter((m: Json) => m.role !== "notice").map((m: Json) => (
                    <div key={m.id} className={`msg ${m.role}`}>
                      {m.role === "assistant" && m.model && <div className="muted small">{m.model}</div>}
                      <Markdown text={m.text} />
                    </div>
                  ))}
                  {!preview.messages.length && <p className="muted">No messages.</p>}
                </div>
              </>
            )}
          </aside>
        )}
      </div>
    </div>
  );
}
