/** Profile → Usage: every Research session (prompt, skill or scanner) with when it was created, its
 * last response, the estimated cost and the model(s) used. Rows stay after a session is moved to
 * Trash or deleted permanently. */
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, Json } from "../api";
import { useSettings } from "../settings";
import { errorText } from "../TwoPane";

type SortKey = "created_at" | "last_response_at" | "cost" | "title" | "model";
const RANGES: [string, number | null][] = [["Last 7 days", 7], ["Last 30 days", 30], ["Last 90 days", 90], ["All time", null]];
const KIND_LABEL: Record<string, string> = { prompt: "Prompt", skill: "Skill", scanner: "Scanner" };
const STATUS_LABEL: Record<string, string> = { active: "Active", trash: "In Trash", deleted: "Deleted" };

export function money(n: number | null | undefined, unpriced = false): string {
  if (n == null) return "n/a";
  const s = n === 0 ? "$0.00" : n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(n < 10 ? 3 : 2)}`;
  return unpriced ? `${s}+` : s;
}

function ModelCell({ row }: { row: Json }) {
  const models: Json[] = row.models ?? [];
  if (!models.length) return <span className="muted">{row.kind === "scanner" ? "None (no AI)" : "None"}</span>;
  return (
    <span className="usage-model" tabIndex={0}>
      <span className={models.length > 1 ? "usage-multiple" : ""}>{row.model}</span>
      <span className="usage-tip" role="tooltip">
        <strong>Cost by model</strong>
        <table>
          <tbody>
            {models.map((m) => (
              <tr key={m.model_id}>
                <td>{m.name}</td>
                <td className="num">{money(m.cost)}</td>
                <td className="num muted">{m.runs} run{m.runs === 1 ? "" : "s"} · {Math.round((m.input + m.output) / 1000).toLocaleString()}k tokens</td>
              </tr>
            ))}
          </tbody>
        </table>
        {row.unpriced && <span className="muted small">A model with no price set (Tools → Models) isn't counted.</span>}
      </span>
    </span>
  );
}

export default function Usage() {
  const { fmt } = useSettings();
  const navigate = useNavigate();
  const [data, setData] = useState<{ items: Json[]; total_cost: number } | null>(null);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [days, setDays] = useState<number | null>(30);
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "created_at", desc: true });

  useEffect(() => { api.get("/usage").then(setData).catch((e) => setError(errorText(e))); }, []);

  const rows = useMemo(() => {
    const since = days == null ? 0 : Date.now() - days * 864e5;
    const term = q.trim().toLowerCase();
    const out = (data?.items ?? []).filter((r) =>
      (!kind || r.kind === kind) && (!status || r.status === status)
      && new Date(r.created_at).getTime() >= since
      && (!term || `${r.title} ${r.prompt} ${r.source} ${r.model} ${(r.models ?? []).map((m: Json) => m.name).join(" ")}`.toLowerCase().includes(term)));
    const val = (r: Json) => sort.key === "cost" ? r.cost : sort.key === "title" || sort.key === "model"
      ? String(r[sort.key] ?? "").toLowerCase() : new Date(r[sort.key] ?? 0).getTime();
    return out.sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0) * (sort.desc ? -1 : 1));
  }, [data, q, kind, status, days, sort]);

  const total = rows.reduce((s, r) => s + (r.cost || 0), 0);
  const byModel = useMemo(() => {
    const m = new Map<string, number>();
    for (const r of rows) for (const x of r.models ?? []) m.set(x.name, (m.get(x.name) ?? 0) + (x.cost ?? 0));
    return [...m.entries()].sort((a, b) => b[1] - a[1]);
  }, [rows]);

  const th = (key: SortKey, label: string, cls = "") => (
    <th className={`sortable ${cls}`} aria-sort={sort.key === key ? (sort.desc ? "descending" : "ascending") : "none"}
        onClick={() => setSort({ key, desc: sort.key === key ? !sort.desc : key !== "title" && key !== "model" })}>
      {label}{sort.key === key ? (sort.desc ? " ▾" : " ▴") : ""}
    </th>
  );

  function exportCsv() {
    const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const lines = [["Session", "Type", "Skill/scanner", "Prompt", "Created", "Last response", "Model", "Cost by model", "Est. cost (USD)", "Status"].join(",")];
    for (const r of rows) {
      lines.push([r.title, KIND_LABEL[r.kind] ?? r.kind, r.source, r.prompt, r.created_at, r.last_response_at ?? "",
                  r.model, (r.models ?? []).map((m: Json) => `${m.name}: ${m.cost ?? "n/a"}`).join("; "),
                  r.cost, STATUS_LABEL[r.status] ?? r.status].map(esc).join(","));
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
    a.download = "usage.csv"; a.click(); URL.revokeObjectURL(a.href);
  }

  return (
    <div className="page usage-page">
      <div className="page-head">
        <div>
          <h2>Usage</h2>
          <p className="muted">Every Research session, prompt, skill or scanner, with its estimated AI cost. Rows are kept
            when a session is moved to Trash or deleted permanently. Costs are estimates from token counts and the prices set
            in Tools → Models.</p>
        </div>
      </div>

      <div className="usage-stats">
        <div className="card stat"><span className="muted small">Estimated cost</span><strong>{money(total)}</strong>
          <span className="muted small">{RANGES.find(([, d]) => d === days)?.[0]}{kind || status || q ? ", filtered" : ""}</span></div>
        <div className="card stat"><span className="muted small">Sessions</span><strong>{rows.length}</strong>
          <span className="muted small">{rows.filter((r) => r.status !== "active").length} deleted or in Trash</span></div>
        <div className="card stat"><span className="muted small">Average per session</span>
          <strong>{money(rows.length ? total / rows.length : 0)}</strong><span className="muted small">&nbsp;</span></div>
        <div className="card stat stat-models"><span className="muted small">By model</span>
          {byModel.length ? byModel.slice(0, 4).map(([n, c]) => (
            <span key={n} className="small usage-bymodel"><span>{n}</span><span className="num">{money(c)}</span></span>
          )) : <span className="muted small">No AI usage</span>}
        </div>
      </div>

      <div className="usage-filters">
        <input type="search" placeholder="Search title, prompt, skill, model…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">All types</option><option value="prompt">Prompts</option>
          <option value="skill">Skills</option><option value="scanner">Scanners</option>
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Any status</option><option value="active">Active</option>
          <option value="trash">In Trash</option><option value="deleted">Deleted</option>
        </select>
        <select value={days ?? ""} onChange={(e) => setDays(e.target.value ? Number(e.target.value) : null)}>
          {RANGES.map(([l, d]) => <option key={l} value={d ?? ""}>{l}</option>)}
        </select>
        <button onClick={exportCsv} disabled={!rows.length}>Export CSV</button>
      </div>

      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <div className="card usage-table-wrap">
          <table className="usage-table">
            <thead>
              <tr>
                {th("title", "Session")}<th>Type</th>{th("created_at", "Created")}{th("last_response_at", "Last response")}
                {th("model", "Model")}{th("cost", "Est. cost", "num")}<th>Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.session_id} className={r.status === "deleted" ? "is-deleted" : ""}>
                  <td className="usage-session">
                    {r.status === "deleted"
                      ? <strong>{r.title}</strong>
                      : <a href={`/research/${r.session_id}`} onClick={(e) => { e.preventDefault(); navigate(`/research/${r.session_id}`); }}><strong>{r.title}</strong></a>}
                    {r.prompt && r.prompt !== r.title && <span className="muted small usage-prompt" title={r.prompt}>{r.prompt}</span>}
                  </td>
                  <td><span className={`badge usage-kind kind-${r.kind}`}>{KIND_LABEL[r.kind] ?? r.kind}</span>
                    {r.source && <div className="muted small">{r.source}</div>}</td>
                  <td className="nowrap">{fmt(r.created_at)}</td>
                  <td className="nowrap">{r.last_response_at ? fmt(r.last_response_at) : <span className="muted">none</span>}</td>
                  <td><ModelCell row={r} /></td>
                  <td className="num nowrap" title={r.unpriced ? "Some runs used a model with no price set, so this is a lower bound" : undefined}>
                    {money(r.cost, r.unpriced)}</td>
                  <td><span className={`usage-status st-${r.status}`}>{STATUS_LABEL[r.status] ?? r.status}</span></td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={7} className="muted">No sessions match.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
