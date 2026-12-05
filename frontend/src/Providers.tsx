/** Tools → Providers: each data provider as a card (status, cost, plan, what it offers and how fresh,
 *  on/off, preferred-for, a call cap, safe settings, test), an "Add provider" form for MCP servers, and
 *  the data categories (rename; which providers offer each). Connections and individual data sources are
 *  app plumbing: they're shown only under Advanced. */
import { useEffect, useState } from "react";
import { api, Json } from "./api";
import { errorText } from "./TwoPane";
import { PricingIcon } from "./Pricing";
import { costIcon, FRESH, grouped, ProviderList, useCategories } from "./SourcePicker";

const COSTS: [string, string][] = [["free", "Free"], ["account", "Free with an account"], ["subscription", "Paid plan"], ["per_call", "Charged per use"]];

/** Ticks for a custom plan: category -> freshness ("" for non-price data). */
function CategoryTicks({ cats, value, onChange }: { cats: Json[]; value: Record<string, string>; onChange: (v: Record<string, string>) => void }) {
  const set = (slug: string, on: boolean) => {
    const next = { ...value };
    if (on) next[slug] = next[slug] ?? ""; else delete next[slug];
    onChange(next);
  };
  return (
    <div className="category-groups">
      {grouped(cats).map(([group, cs]) => (
        <div key={group} className="category-group">
          <div className="category-group-name">{group}</div>
          {cs.map((c) => (
            <div key={c.slug} className="tick-row">
              <label className="inline small" style={{ margin: 0 }} title={c.hint}>
                <input type="checkbox" checked={c.slug in value} onChange={(e) => set(c.slug, e.target.checked)} />{c.label}
              </label>
              {c.slug in value && ["Quotes", "Prices", "Options", "Volatility"].includes(group) && (
                <select className="small" value={value[c.slug]} onChange={(e) => onChange({ ...value, [c.slug]: e.target.value })}>
                  <option value="">freshness not set</option>
                  {Object.entries(FRESH).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              )}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

function ProviderCard({ p, cats, onChanged }: { p: Json; cats: Json[]; onChanged: (p: Json | null) => void }) {
  const [error, setError] = useState("");
  const [settings, setSettings] = useState<Record<string, string>>({});
  const [custom, setCustom] = useState<Record<string, string> | null>(null);
  const [cap, setCap] = useState<string>(p.max_calls_per_run ?? "");
  const [test, setTest] = useState<Json[] | null>(null);
  const [testing, setTesting] = useState(false);
  useEffect(() => {
    setSettings(Object.fromEntries(p.settings.map((s: Json) => [s.key, s.value ?? ""])));
    setCap(p.max_calls_per_run ?? "");
    setCustom(null);
  }, [p]);
  const label = (slug: string) => cats.find((c) => c.slug === slug)?.label ?? slug;

  async function put(body: Json) {
    setError("");
    try { onChanged(await api.put(`/data-providers/${p.id}`, body)); } catch (e: any) { setError(errorText(e)); }
  }
  async function runTest() {
    setTesting(true); setTest(null); setError("");
    try { const r = await api.post(`/data-providers/${p.id}/test`, {}); setTest(r.results); onChanged(r.provider); }
    catch (e: any) { setError(errorText(e)); }
    finally { setTesting(false); }
  }
  async function remove() {
    if (!confirm(`Delete ${p.name}? Its functions are removed from the team.`)) return;
    try { await api.del(`/data-providers/${p.id}`); onChanged(null); } catch (e: any) { setError(errorText(e)); }
  }
  const offered = Object.entries(p.offered as Record<string, string>);
  const settingsDirty = p.settings.some((s: Json) => (settings[s.key] ?? "") !== (s.value ?? ""));
  const issues = Object.entries(p.issues ?? {}) as [string, Json][];
  const fnName = (slug: string) => p.functions.find((f: Json) => f.slug === slug)?.name ?? slug;

  return (
    <div className={`provider-card ${p.enabled ? "" : "off"}`}>
      <div className="provider-head">
        <span className={`dot ${p.enabled && p.ready ? "ok" : "off"}`} title={p.ready ? "Ready" : p.reason ?? ""} />
        <PricingIcon pricing={costIcon(p.cost)} />
        <strong>{p.name}</strong>
        <span className="muted small">{p.cost_label}{p.builtin ? "" : " · added by you"}</span>
        <label className="inline prov-switch" style={{ marginLeft: "auto" }}>
          <input type="checkbox" checked={p.enabled} onChange={(e) => put({ enabled: e.target.checked })} />
          {p.enabled ? "On" : "Off"}
        </label>
      </div>
      {p.enabled && !p.ready && <p className="error small" style={{ margin: "2px 0" }}>Not ready: {p.reason}</p>}
      {p.coverage && <p className="muted small" style={{ margin: "2px 0 6px" }}>{p.coverage}</p>}

      <div className="provider-row">
        <span className="provider-label">Your plan</span>
        <select value={p.plan} onChange={(e) => put({ plan: e.target.value })} style={{ maxWidth: 300 }}>
          {p.plans.map((x: Json) => <option key={x.slug} value={x.slug}>{x.name === x.cost_label ? x.name : `${x.name} · ${x.cost_label}`}</option>)}
          <option value="custom">Custom: I'll tick what my plan includes</option>
        </select>
      </div>
      {p.plan_note && <p className="muted small" style={{ margin: "2px 0 0 110px" }}>{p.plan_note}</p>}

      <div className="provider-row">
        <span className="provider-label">Offers</span>
        <span className="offer-chips">
          {offered.length === 0 && <span className="muted small">nothing yet{p.plan === "custom" ? ": tick what your plan includes" : ""}</span>}
          {offered.map(([c, f]) => (
            <span key={c} className={`offer-chip ${p.preferred.includes(c) ? "preferred" : ""}`}>
              {label(c)}{f && <span className={`fresh fresh-${f}`}>{FRESH[f]}</span>}
            </span>
          ))}
        </span>
      </div>
      {p.plan === "custom" && (
        <div className="provider-sub">
          {custom === null
            ? <button className="link" onClick={() => setCustom({ ...p.custom_categories })}>Change what this plan includes</button>
            : (
              <>
                <CategoryTicks cats={cats} value={custom} onChange={setCustom} />
                <div className="actions">
                  <button className="primary" onClick={() => put({ custom_categories: custom })}>Save</button>
                  <button onClick={() => setCustom(null)}>Cancel</button>
                </div>
              </>
            )}
        </div>
      )}

      {offered.length > 0 && (
        <div className="provider-row">
          <span className="provider-label">Preferred for</span>
          <span className="offer-chips">
            {offered.map(([c]) => {
              const on = p.preferred.includes(c);
              return (
                <button key={c} type="button" className={`pref-toggle ${on ? "on" : ""}`} aria-pressed={on}
                        title={on ? "Analysts use this provider first for this data" : "Mark as preferred for this data"}
                        onClick={() => put({ preferred: on ? p.preferred.filter((x: string) => x !== c) : [...p.preferred, c] })}>
                  {on ? "★ " : ""}{label(c)}
                </button>
              );
            })}
          </span>
        </div>
      )}

      <div className="provider-row">
        <span className="provider-label">Calls per run</span>
        <input type="number" min={0} placeholder="no cap" value={cap} style={{ maxWidth: 110 }}
               onChange={(e) => setCap(e.target.value)}
               onBlur={() => { if (String(cap) !== String(p.max_calls_per_run ?? "")) put({ max_calls_per_run: cap === "" ? null : Number(cap) }); }} />
        <span className="muted small">a cap for per-use or rate-limited plans</span>
      </div>

      {p.settings.length > 0 && (
        <div className="provider-sub">
          {p.settings.map((s: Json) => (
            <div key={s.key}>
              <label>{s.label}</label>
              <input value={settings[s.key] ?? ""} placeholder={s.help} onChange={(e) => setSettings({ ...settings, [s.key]: e.target.value })} />
            </div>
          ))}
          {settingsDirty && <div className="actions"><button className="primary" onClick={() => put({ settings })}>Save setting</button></div>}
        </div>
      )}
      {p.env.length > 0 && (
        <p className="muted small env-list">In .env: {p.env.map((e: Json) => (
          <span key={e.name}><code>{e.name}</code> {e.set ? "✓ set" : <em>not set{e.hint ? ` (${e.hint})` : ""}</em>}</span>
        ))}</p>
      )}

      {issues.length > 0 && (
        <div className="provider-issues">
          <strong className="small">Problems seen in use</strong>
          <ul>
            {issues.map(([slug, i]) => (
              <li key={slug} className="small">{fnName(slug)}: refused {i.count} time{i.count === 1 ? "" : "s"}, last {new Date(i.last).toLocaleString()} — {i.message}
                <span className="muted"> Check your plan includes this.</span></li>
            ))}
          </ul>
          <button className="link" onClick={async () => onChanged(await api.post(`/data-providers/${p.id}/clear-issues`, {}))}>Clear</button>
        </div>
      )}

      <div className="actions" style={{ marginTop: 6 }}>
        <button onClick={runTest} disabled={testing || !p.enabled}>{testing ? "Testing…" : "Test"}</button>
        {!p.builtin && <button onClick={remove}>Delete</button>}
        {error && <span className="error small">{error}</span>}
      </div>
      {test && (
        <ul className="test-results">
          {test.map((r, i) => (
            <li key={i} className="small"><span className={`dot ${r.ok ? "ok" : r.ok === false ? "bad" : "off"}`} />
              <strong>{r.name}</strong>: <span className="muted">{r.result}</span></li>
          ))}
        </ul>
      )}

      <details className="provider-advanced">
        <summary className="small muted">Advanced: {p.functions.length} function{p.functions.length === 1 ? "" : "s"}</summary>
        {p.functions.length === 0 && <p className="muted small">No functions: this provider can't supply any data. Delete it if you don't need it.</p>}
        <ul className="plain">
          {p.functions.map((f: Json) => (
            <li key={f.id} className="small">
              <label className="inline" style={{ margin: 0 }}>
                <input type="checkbox" checked={f.enabled}
                       onChange={async (e) => { await api.put(`/tools/${f.id}`, { enabled: e.target.checked }); onChanged({ ...p, functions: p.functions.map((x: Json) => x.id === f.id ? { ...x, enabled: e.target.checked } : x) }); }} />
                <span className={`dot ${f.available ? "ok" : "off"}`} title={f.reason ?? "Ready"} />{f.name}
              </label>
              <span className="muted"> · {f.categories.map(label).join(", ") || "not on your plan"}</span>
              {f.notes && <div className="muted fn-notes">{f.notes}</div>}
              {f.kind === "python" && (
                <div className="muted fn-notes">Results reused for{" "}
                  <input type="number" min={0} className="small" style={{ width: 80 }} defaultValue={f.config?.cache_seconds ?? ""}
                         placeholder="default"
                         onBlur={(e) => api.put(`/tools/${f.id}`, { config: { ...f.config, cache_seconds: e.target.value === "" ? undefined : Number(e.target.value) } })} /> seconds</div>
              )}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

function AddProvider({ cats, onAdded }: { cats: Json[]; onAdded: () => void }) {
  const blank = { name: "", url: "", secret_env: "", cost: "subscription", categories: {} as Record<string, string> };
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(blank);
  const [error, setError] = useState("");
  async function save() {
    setError("");
    try { await api.post("/data-providers", form); setForm(blank); setOpen(false); onAdded(); }
    catch (e: any) { setError(errorText(e)); }
  }
  if (!open) return <button onClick={() => setOpen(true)}>+ Add provider</button>;
  return (
    <div className="provider-card add-provider">
      <strong>Add a provider (MCP server)</strong>
      <p className="muted small">Built-in providers come with app updates. Others can be added if they run an MCP server.
        After adding, use Test to list the server's tools.</p>
      <label>Name</label>
      <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Acme Market Data" />
      <label>MCP server address</label>
      <input value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="https://…/mcp" />
      <label>Environment variable that holds the key <span className="muted small">· its value goes in .env, never here</span></label>
      <input value={form.secret_env} onChange={(e) => setForm({ ...form, secret_env: e.target.value.toUpperCase() })} placeholder="ACME_API_KEY (optional)" />
      <label>Cost</label>
      <select value={form.cost} onChange={(e) => setForm({ ...form, cost: e.target.value })} style={{ maxWidth: 240 }}>
        {COSTS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <label>What it offers on your plan</label>
      <CategoryTicks cats={cats} value={form.categories} onChange={(categories) => setForm({ ...form, categories })} />
      <div className="actions">
        <button className="primary" disabled={!form.name.trim() || !form.url.trim()} onClick={save}>Add</button>
        <button onClick={() => { setOpen(false); setForm(blank); }}>Cancel</button>
        {error && <span className="error small">{error}</span>}
      </div>
    </div>
  );
}

function CategoryTable({ cats, reload }: { cats: Json[]; reload: () => void }) {
  const [editing, setEditing] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  async function rename(slug: string) {
    setError("");
    try { await api.put(`/data-categories/${slug}`, { label: name }); setEditing(null); reload(); }
    catch (e: any) { setError(errorText(e)); }
  }
  return (
    <section className="defaults-panel">
      <h2 style={{ margin: "0 0 4px" }}>Data categories</h2>
      <p className="muted small" style={{ margin: "0 0 8px", maxWidth: 860 }}>The standard kinds of data, and which providers offer
        each on your plans (★ preferred). Team members and skills can be limited to some categories; by default they pick
        from any provider. Click a name to rename it.</p>
      {error && <p className="error small">{error}</p>}
      <table className="category-table">
        <tbody>
          {grouped(cats).map(([group, cs]) => [
            <tr key={group} className="group-row"><th colSpan={3}>{group}</th></tr>,
            ...cs.map((c) => (
              <tr key={c.slug}>
                <td className="cat-name">
                  {editing === c.slug ? (
                    <span className="inline">
                      <input value={name} autoFocus onChange={(e) => setName(e.target.value)}
                             onKeyDown={(e) => { if (e.key === "Enter") rename(c.slug); if (e.key === "Escape") setEditing(null); }} />
                      <button className="link" onClick={() => rename(c.slug)}>Save</button>
                    </span>
                  ) : (
                    <button className="link" title={`${c.hint}${c.label !== c.default_label ? ` (originally ${c.default_label})` : ""}`}
                            onClick={() => { setEditing(c.slug); setName(c.label); }}>{c.label}</button>
                  )}
                </td>
                <td><ProviderList cat={c} /></td>
                <td className="muted small">{c.used_by.length ? `Limited to it: ${c.used_by.join(", ")}` : ""}</td>
              </tr>
            )),
          ])}
        </tbody>
      </table>
    </section>
  );
}

export default function Providers({ header }: { header: React.ReactNode }) {
  const [items, setItems] = useState<Json[] | null>(null);
  const { cats, reload: reloadCats } = useCategories();
  const load = () => { api.get("/data-providers").then(setItems).catch(() => setItems([])); reloadCats(); };
  useEffect(load, []);
  const changed = (id: number) => (p: Json | null) => {
    if (p === null) { load(); return; }
    setItems((xs) => (xs ?? []).map((x) => (x.id === id ? p : x)));
    reloadCats();
  };
  return (
    <div className="page providers-page">
      {header}
      <h1 style={{ marginBottom: 4 }}>Providers</h1>
      <p className="muted small" style={{ maxWidth: 860, marginTop: 0 }}>
        Where the team's data comes from. Pick your plan so the app knows what each provider gives you and how fresh it
        is; switch off one you don't use; mark one preferred for some data. Analysts see these providers and pick the ones
        that fit each question, preferring yours, then free or plan-included ones.
      </p>
      <div style={{ margin: "8px 0 12px" }}><AddProvider cats={cats} onAdded={load} /></div>
      {items === null ? <p className="muted">Loading…</p> : (
        <div className="provider-grid">
          {items.map((p) => <ProviderCard key={p.id} p={p} cats={cats} onChanged={changed(p.id)} />)}
        </div>
      )}
      <CategoryTable cats={cats} reload={reloadCats} />
    </div>
  );
}
