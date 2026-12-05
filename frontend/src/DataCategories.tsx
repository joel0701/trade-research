/** Tools → Data sources → Data categories: rename a category, and set which connections supply it,
 *  each switched on or off, in priority order. Team members and skills pick categories and use the
 *  switched-on connections' sources in this order; scanners pick sources from the Scanners category. */
import { useEffect, useState } from "react";
import { api, Json } from "./api";
import { errorText } from "./TwoPane";
import { PricingIcon } from "./Pricing";
import { ConnectionOrder, entryReady, useCategories } from "./SourcePicker";

export default function DataCategories({ onChanged }: { onChanged?: () => void }) {
  const { cats, status, reload } = useCategories();
  const [selected, setSelected] = useState<string | null>(null);
  const [draft, setDraft] = useState<Json | null>(null);
  const [tools, setTools] = useState<Json[]>([]);
  const [connections, setConnections] = useState<Json[]>([]);
  const [adding, setAdding] = useState<string>("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const loadTools = () => {
    api.get("/tools").then((ts) => setTools(ts.filter((t: Json) => t.kind !== "model"))).catch(() => {});
    api.get("/connections").then(setConnections).catch(() => {});
  };
  useEffect(loadTools, []);
  useEffect(() => { if (!selected && cats.length) setSelected(cats[0].slug); }, [cats]);
  const cat = cats.find((c) => c.slug === selected);
  useEffect(() => { setDraft(cat ? structuredClone(cat) : null); setAdding(""); setError(""); }, [cat]);

  const dirty = !!draft && !!cat && JSON.stringify(
    [draft.label, draft.hint, draft.connections.map((e: Json) => [e.connection_id, e.tool_id, e.enabled])]) !== JSON.stringify(
    [cat.label, cat.hint, cat.connections.map((e: Json) => [e.connection_id, e.tool_id, e.enabled])]);

  async function save() {
    if (!draft) return;
    setError(""); setMsg("");
    try {
      await api.put(`/data-categories/${draft.slug}`, {
        label: draft.label, hint: draft.hint,
        connections: draft.connections.map((e: Json) => ({ connection_id: e.connection_id, tool_id: e.tool_id, enabled: e.enabled })),
      });
      setMsg("Saved"); setTimeout(() => setMsg(""), 2000);
      reload(); onChanged?.();
    } catch (e: any) { setError(errorText(e)); }
  }

  /** Put a source in or take it out of this category (its Categories setting). */
  async function setMember(toolId: number, on: boolean) {
    const t = tools.find((x) => x.id === toolId);
    if (!t || !draft) return;
    const caps: string[] = t.capabilities ?? [];
    const next = on ? [...caps, draft.slug] : caps.filter((c) => c !== draft.slug);
    setError("");
    try {
      await api.put(`/tools/${toolId}`, { capabilities: next });
      loadTools(); reload(); onChanged?.();
    } catch (e: any) { setError(errorText(e)); }
  }

  const move = (i: number, d: number) => {
    const list = [...draft!.connections];
    const j = i + d;
    if (j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]];
    setDraft({ ...draft, connections: list });
  };
  const toggle = (i: number, enabled: boolean) =>
    setDraft({ ...draft, connections: draft!.connections.map((e: Json, k: number) => (k === i ? { ...e, enabled } : e)) });

  const inCat = new Set((draft?.connections ?? []).map((e: Json) => e.connection_id));
  const addable = connections.filter((c) => !inCat.has(c.id) && tools.some((t) => t.connection_id === c.id));

  return (
    <section className="defaults-panel data-categories">
      <h2 style={{ margin: "0 0 4px" }}>Data categories</h2>
      <p className="muted small" style={{ margin: "0 0 10px", maxWidth: 860 }}>
        Team members and skills pick categories, not sources. Each category lists the connections that supply it:
        switch off one you don't use (e.g. an expired subscription) and order the rest. Members use the first
        that has the data and fall back to the next; one that isn't ready (no key, gateway not running) is skipped.
      </p>
      <div className="split">
        <div className="list">
          {cats.map((c) => (
            <div key={c.slug} className={`row ${c.slug === selected ? "active" : ""}`} onClick={() => setSelected(c.slug)}>
              <span>{c.label}</span>
              <span className="muted small nowrap">{c.connections.filter((e: Json) => e.enabled).length}/{c.connections.length}</span>
            </div>
          ))}
        </div>
        {draft && cat && (
          <div className="card">
            <label>Name</label>
            <input value={draft.label} onChange={(e) => setDraft({ ...draft, label: e.target.value })} />
            <label>Description</label>
            <input value={draft.hint} onChange={(e) => setDraft({ ...draft, hint: e.target.value })} />
            <label>Connections <span className="muted small">· in priority order: the first switched-on, ready one is used first</span></label>
            {draft.connections.length === 0 && <p className="muted small">No connection supplies this category yet. Add one below.</p>}
            <ol className="conn-list">
              {draft.connections.map((e: Json, i: number) => (
                <li key={`${e.connection_id}:${e.tool_id}`} className={e.enabled && e.connection_enabled ? "" : "off"}>
                  <div className="conn-head">
                    <span className="conn-rank">{i + 1}</span>
                    <button type="button" className="link" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up">▲</button>
                    <button type="button" className="link" disabled={i === draft.connections.length - 1} onClick={() => move(i, 1)} aria-label="Move down">▼</button>
                    <label className="inline" style={{ margin: 0 }}>
                      <input type="checkbox" checked={e.enabled} onChange={(ev) => toggle(i, ev.target.checked)} />
                      <span className={`dot ${entryReady(e, status) ? "ok" : "off"}`} /><PricingIcon pricing={e.pricing} />
                      <strong>{e.name}</strong>
                    </label>
                    {!e.connection_enabled && <span className="muted small">· connection switched off in Connections</span>}
                    {e.enabled && e.connection_enabled && !entryReady(e, status) && <span className="muted small">· not ready, skipped</span>}
                  </div>
                  <div className="checks conn-sources">
                    {tools.filter((t) => (e.connection_id != null ? t.connection_id === e.connection_id : t.id === e.tool_id)).map((t) => {
                      const member = (t.capabilities ?? []).includes(draft.slug);
                      return (
                        <label key={t.id} className="small" title={status[t.id]?.reason ?? t.notes ?? ""}>
                          <input type="checkbox" checked={member} onChange={(ev) => setMember(t.id, ev.target.checked)} />
                          {t.name}{!t.enabled && <span className="muted"> (source off)</span>}
                        </label>
                      );
                    })}
                  </div>
                </li>
              ))}
            </ol>
            {addable.length > 0 && (
              <div className="inline" style={{ marginTop: 6 }}>
                <select value={adding} onChange={(e) => setAdding(e.target.value)} style={{ maxWidth: 320 }}>
                  <option value="">Add a connection…</option>
                  {addable.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </div>
            )}
            {adding && (
              <div className="conn-add">
                <p className="muted small">Tick the {connections.find((c) => String(c.id) === adding)?.name} sources that supply {draft.label}:</p>
                <div className="checks">
                  {tools.filter((t) => String(t.connection_id) === adding).map((t) => (
                    <label key={t.id} className="small">
                      <input type="checkbox" checked={(t.capabilities ?? []).includes(draft.slug)}
                             onChange={(ev) => setMember(t.id, ev.target.checked)} />{t.name}
                    </label>
                  ))}
                </div>
              </div>
            )}
            <p className="muted small">Ticking or unticking a source saves right away (it's the source's Categories setting).
              A connection with no sources ticked leaves the category.</p>
            {cat.used_by.length > 0 && <p className="muted small">Used by: {cat.used_by.join(", ")}.</p>}
            {cat.scanners && <p className="muted small">Scanners pick their sources from this category (Scanners → Config).</p>}
            <p className="muted small">Members get: <ConnectionOrder cat={cat} status={status} /></p>
            <div className="actions">
              <button className="primary" disabled={!dirty || !draft.label.trim()} onClick={save}>Save</button>
              {dirty && <button onClick={() => setDraft(structuredClone(cat))}>Discard</button>}
              {(msg || error) && <span className={error ? "error small" : "muted small"}>{error || msg}</span>}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
