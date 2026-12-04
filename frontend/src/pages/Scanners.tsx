import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, Json } from "../api";
import { Field, JsonField, Toggle, useCrud } from "../admin";
import { Dialog, errorText, Section, TwoPane, useDraft } from "../TwoPane";
import { Gear, Radar } from "../icons";
import { useSources } from "../SourcePicker";
import { PricingIcon } from "../Pricing";
import SummaryCard, { DetailTabs, useDetailTab } from "../SummaryCard";

type Option = { code: string; label: string };

const RULES_HELP = 'Rules: {"all": [...]}, {"any": [...]}, {"not": rule}, or a condition like '
  + '{"field": "rsi_14", "op": "<", "value": 30} / {"field": "close", "op": ">", "field2": "sma_200"}. '
  + "Fields: close, volume, avg_volume_20, rel_volume, sma_20, sma_50, sma_200, rsi_14, macd, macd_signal, "
  + "macd_hist, atr_14, pct_change_1d/5d/20d, high_52w, low_52w, pct_from_52w_high.";

function NumberField({ label, value, onChange, hint }:
  { label: string; value: number | undefined; onChange: (v: number | undefined) => void; hint?: string }) {
  return (
    <>
      <label>{label}{hint && <span className="muted small"> · {hint}</span>}</label>
      <input type="number" value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? undefined : Number(e.target.value))} />
    </>
  );
}

const BLANK = { slug: "", name: "New scanner", description: "", source: "rules", params: {}, universe: [], rules: { all: [] },
                sort_by: null, limit: 25, summary: "", enabled: true };

/** Overview: what's asked when you run it, that no model runs, skills built on it, and the summary. */
function ScannerOverview({ scanner, codes, locations, universes, skills, onSaveSummary }: {
  scanner: Json; codes: Option[]; locations: Option[]; universes: Universe[]; skills: Json[];
  onSaveSummary: (summary: string) => Promise<unknown>;
}) {
  const ibkr = scanner.source === "ibkr";
  const p = scanner.params ?? {};
  const list = universes.find((u) => u.key === scanner.universe_index);
  const extra: string[] = scanner.universe ?? [];
  const money = (n: number | undefined, unit = "") => (n == null ? <span className="muted">none</span> : `${unit}${n.toLocaleString()}`);
  const rows: [string, React.ReactNode][] = ibkr ? [
    ["IBKR scan", codes.find((c) => c.code === p.scan_code)?.label ?? p.scan_code ?? "—"],
    ["Market", locations.find((l) => l.code === (p.location ?? "STK.US.MAJOR"))?.label ?? p.location],
    ["Results from IBKR", p.rows ?? 25],
    ["Min price", money(p.above_price, "$")],
    ["Min volume", money(p.above_volume)],
    ["Min market cap ($M)", money(p.market_cap_above, "$")],
  ] : [
    ["Stocks to scan", list ? `${list.label}${list.count ? ` (${list.count})` : ""}` : `Custom list (${extra.length} tickers)`],
    ...(list && extra.length ? [["Extra tickers", extra.join(", ")] as [string, React.ReactNode]] : []),
  ];
  const usedBy = skills.filter((k) => k.screener_id === scanner.id);
  return (
    <div className="overview">
      <div className="overview-grid">
        <section className="card">
          <h3>Inputs</h3>
          <table className="inputs-table">
            <thead><tr><th>Asked when you run it</th><th>Default</th></tr></thead>
            <tbody>{rows.map(([k, v]) => <tr key={k}><td>{k}</td><td>{v}</td></tr>)}</tbody>
          </table>
          <p className="muted small">Changes in the Run dialog apply to that run only.
            Up to {scanner.limit} results{scanner.sort_by ? `, sorted by ${scanner.sort_by}` : ""}.</p>
        </section>
        <section className="card">
          <h3>Model</h3>
          <p className="overview-line"><strong>None: no AI model runs</strong></p>
          <p className="muted small">{ibkr ? "IBKR finds the stocks" : "The rule engine finds the stocks"}; the results are shown
            in a new Research session at no cost. Ask about them there, or build a skill on this scanner to have them evaluated
            automatically.</p>
          {usedBy.length > 0 && <p className="muted small">Skills built on it: {usedBy.map((k) => k.name).join(", ")}.</p>}
        </section>
      </div>
      <SummaryCard kind="scanner" item={scanner} onSave={onSaveSummary} />
    </div>
  );
}

/** What the scan itself uses. After the results, the Lead analyses them like any research question. */
function ScanData({ source }: { source: string }) {
  const { tools, status } = useSources();
  const bySlug = (slug: string) => tools.find((t) => t.slug === slug);
  const item = (slug: string, role: string) => {
    const t = bySlug(slug);
    if (!t) return null;
    const st = status[t.id];
    return (
      <li key={slug} title={t.notes ?? ""}>
        <span className={`dot ${st?.available ? "ok" : "off"}`} /><PricingIcon pricing={st?.pricing} />
        <strong>{t.name}</strong> <span className="muted small">· {role}{st && !st.available ? ` · ${st.reason}` : ""}</span>
      </li>
    );
  };
  return (
    <>
      <label>Scan data</label>
      <ul className="plain scan-data">
        {source === "ibkr"
          ? [item("ibkr_gw_scanner", "runs the scan"), item("technical_snapshot", "adds indicator columns (RSI, moving averages…) used by rules and sorting")]
          : [item("technical_snapshot", "daily bars for each ticker; indicators computed here")]}
      </ul>
      <p className="muted small">
        Running a scanner only scans and shows the results: no AI model runs and nothing is charged. Ask about the
        results afterwards (with the Research default and the full team), or build a skill on this scanner to have
        the Lead evaluate the results automatically.
      </p>
    </>
  );
}

type Universe = { key: string; label: string; count: number | null };

/** Choose an index to scan (or a custom list); the ticker field then holds extra tickers. */
function IndexSelect({ universes, value, onChange }: { universes: Universe[]; value: string; onChange: (v: string) => void }) {
  return (
    <>
      <label>Stocks to scan</label>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Custom ticker list</option>
        {universes.map((u) => <option key={u.key} value={u.key}>{u.label}{u.count ? ` (${u.count} stocks)` : ""}</option>)}
      </select>
      {value && <p className="muted small">The list is refreshed on its own schedule (Tools → Stock lists). A large list
        takes about a minute to scan the first time (free Yahoo data, no AI cost); re-running within 15 minutes is quick.</p>}
    </>
  );
}

/** Asks for this run's settings (pre-filled from the scanner; not saved), then runs it into a new session. */
function RunScannerDialog({ scanner, codes, locations, universes, onClose }: {
  scanner: Json; codes: Option[]; locations: Option[]; universes: Universe[]; onClose: () => void;
}) {
  const [index, setIndex] = useState<string>(scanner.universe_index ?? "");
  const navigate = useNavigate();
  const ibkr = scanner.source === "ibkr";
  const [p, setP] = useState<Record<string, any>>({ ...(scanner.params ?? {}) });
  const [universe, setUniverse] = useState((scanner.universe ?? []).join(", "));
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const tickers = universe.split(/[\s,]+/).map((x: string) => x.trim().toUpperCase()).filter(Boolean);
  const code = codes.find((c) => c.code === p.scan_code)?.label ?? p.scan_code;
  const market = locations.find((l) => l.code === (p.location ?? "STK.US.MAJOR"))?.label ?? p.location;

  async function run() {
    setRunning(true); setError("");
    try {
      const body = ibkr
        ? { params: { rows: p.rows, above_price: p.above_price, above_volume: p.above_volume, market_cap_above: p.market_cap_above } }
        : { universe: tickers, universe_index: index };
      const r = await api.post(`/screeners/${scanner.id}/run`, body);
      navigate(`/research/${r.session_id}`);  // results only; you ask about them next
    } catch (e: any) { setError(errorText(e)); setRunning(false); }
  }

  return (
    <Dialog title={`Run: ${scanner.name}`} onClose={onClose} tone="green" icon={<Radar />}
            subtitle={ibkr ? <>IBKR scan <strong>{code}</strong> over <strong>{market}</strong></> : "Rule-based scan of your ticker list"}>
      <p className="muted small">Changes here apply to this run only. Shows the results; no AI model runs.</p>
      <form onSubmit={(e) => { e.preventDefault(); run(); }}>
        {ibkr ? (
          <div className="grid-3">
            <div><NumberField label="Results from IBKR" hint="max 50" value={p.rows} onChange={(rows) => setP({ ...p, rows })} /></div>
            <div><NumberField label="Min price ($)" value={p.above_price} onChange={(above_price) => setP({ ...p, above_price })} /></div>
            <div><NumberField label="Min volume" value={p.above_volume} onChange={(above_volume) => setP({ ...p, above_volume })} /></div>
            <div><NumberField label="Min market cap" hint="$ millions" value={p.market_cap_above} onChange={(market_cap_above) => setP({ ...p, market_cap_above })} /></div>
          </div>
        ) : (
          <>
            <IndexSelect universes={universes} value={index} onChange={setIndex} />
            <label>{index ? `Extra tickers (${tickers.length}, optional)` : `Tickers to scan (${tickers.length})`}</label>
            <textarea rows={3} value={universe} onChange={(e) => setUniverse(e.target.value)} />
          </>
        )}
        {error && <p className="error">{error}</p>}
        <div className="actions">
          <button className="primary" disabled={running || (!ibkr && !index && tickers.length === 0)}>{running ? "Scanning…" : "Scan"}</button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}

export default function Scanners() {
  const crud = useCrud("/screeners");
  const { draft, set } = useDraft(crud.selected);
  const [codes, setCodes] = useState<Option[]>([]);
  const [locations, setLocations] = useState<Option[]>([]);
  const [running, setRunning] = useState(false);
  const [universes, setUniverses] = useState<Universe[]>([]);
  const [skills, setSkills] = useState<Json[]>([]);
  const [tab, setTab] = useDetailTab("scanners.tab");
  useEffect(() => {
    api.get("/skills").then(setSkills).catch(() => {});
    api.get("/scanner-options").then((o) => { setCodes(o.scan_codes); setLocations(o.locations); }).catch(() => {});
    api.get("/universes").then(setUniverses).catch(() => {});
  }, []);
  useEffect(() => { if (!crud.selected && crud.items.length) crud.setSelected(crud.items[0]); }, [crud.items]);

  const s = draft;
  const p = s?.params ?? {};
  const setP = (patch: Record<string, unknown>) => set({ params: { ...p, ...patch } });
  const badge = (x: Json) => <span className={`badge ${x.source === "ibkr" ? "badge-ibkr" : ""}`}>{x.source === "ibkr" ? "IBKR" : "Rules"}</span>;

  return (
    <TwoPane title="Scanners" panelKey="scanners" items={crud.items} selectedId={crud.selected?.id}
             onSelect={crud.setSelected} onNew={() => { crud.setSelected(structuredClone(BLANK)); setTab("config"); }} rowExtra={badge}>
      {!s ? <p className="muted">Select a scanner, or create one with + New.</p> : (
        <div className="detail">
          <div className="detail-head">
            <div>
              <h2>{s.name || "Untitled scanner"} {badge(s)}</h2>
              {s.description && <p className="muted">{s.description}</p>}
            </div>
            <button className="primary run-btn" disabled={!s.id || !s.enabled}
                    title={!s.id ? "Save the scanner first" : !s.enabled ? "Enable the scanner to run it" : "Run this scanner"}
                    onClick={() => setRunning(true)}>▶ Run</button>
          </div>
          <DetailTabs tab={tab} onChange={setTab} />
          {tab === "overview" ? (
            <ScannerOverview scanner={s} codes={codes} locations={locations} universes={universes} skills={skills}
                             onSaveSummary={async (summary) => {
                               if (!(await crud.save({ ...s, summary }))) throw new Error("Couldn't save the summary.");
                             }} />
          ) : (
          <div className="cfg-stack">
            <Section tone="blue" icon={<Gear />} title="Setup">
            <Field label="Name" value={s.name} onChange={(name) => set({ name })} />
            <div className="grid-2">
              <div><Field label="Slug" value={s.slug} onChange={(slug) => set({ slug })} /></div>
              <div><Field label="Description" value={s.description} onChange={(description) => set({ description })} /></div>
            </div>
            <Toggle label="Enabled" value={s.enabled} onChange={(enabled) => set({ enabled })} />
            </Section>
            <Section tone="amber" icon={<Radar />} title="Scan" hint="no LLM: IBKR or the rule engine finds the stocks">
            <label>Type</label>
            <select value={s.source ?? "rules"} onChange={(e) => set({ source: e.target.value,
              params: e.target.value === "ibkr" && !p.scan_code ? { scan_code: "TOP_PERC_GAIN", location: "STK.US.MAJOR", rows: 25 } : p })}>
              <option value="rules">Rule-based: your rules over an index or a list of tickers (Yahoo data)</option>
              <option value="ibkr">IBKR market scanner: IBKR scans the whole market (needs IB Gateway)</option>
            </select>

            {s.source === "ibkr" ? (
              <>
                <label>IBKR scan</label>
                <select value={p.scan_code ?? ""} onChange={(e) => setP({ scan_code: e.target.value })}>
                  {codes.map((c) => <option key={c.code} value={c.code}>{c.label} ({c.code})</option>)}
                  {p.scan_code && !codes.some((c) => c.code === p.scan_code) && <option value={p.scan_code}>{p.scan_code}</option>}
                </select>
                <p className="muted small">IBKR defines how each scan ranks stocks; it publishes the scan types and filters but not every formula.</p>
                <label>Market</label>
                <select value={p.location ?? "STK.US.MAJOR"} onChange={(e) => setP({ location: e.target.value })}>
                  {locations.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
                </select>
                <div className="grid-3">
                  <div><NumberField label="Results from IBKR" hint="max 50" value={p.rows} onChange={(rows) => setP({ rows })} /></div>
                  <div><NumberField label="Min price ($)" value={p.above_price} onChange={(above_price) => setP({ above_price })} /></div>
                  <div><NumberField label="Min volume" value={p.above_volume} onChange={(above_volume) => setP({ above_volume })} /></div>
                  <div><NumberField label="Min market cap" hint="$ millions" value={p.market_cap_above} onChange={(market_cap_above) => setP({ market_cap_above })} /></div>
                </div>
                <JsonField label="Extra rules (optional) applied to IBKR's results" value={s.rules} onChange={(rules) => set({ rules })} rows={5} />
                <p className="muted small">{RULES_HELP} Leave as {"{}"} to keep IBKR's results as they are.</p>
              </>
            ) : (
              <>
                <IndexSelect universes={universes} value={s.universe_index ?? ""}
                             onChange={(v) => set({ universe_index: v || null })} />
                <Field label={s.universe_index ? "Extra tickers to include (optional, comma-separated)" : "Tickers (comma-separated)"}
                       value={(s.universe ?? []).join(", ")} multiline rows={3}
                       onChange={(v) => set({ universe: v.split(/[\s,]+/).map((x) => x.trim().toUpperCase()).filter(Boolean) })} />
                <JsonField label="Rules" value={s.rules} onChange={(rules) => set({ rules })} rows={10} />
                <p className="muted small">{RULES_HELP}</p>
              </>
            )}
            <Field label={s.source === "ibkr" ? "Sort by (empty = IBKR's ranking; prefix - for descending)" : "Sort by (field; prefix with - for descending)"}
                   value={s.sort_by ?? ""} onChange={(v) => set({ sort_by: v || null })} />
            <label>Max results</label>
            <input type="number" value={s.limit} onChange={(e) => set({ limit: Number(e.target.value) })} />
            <ScanData source={s.source} />
            </Section>
            <div className="cfg-actions">
              {crud.error && <p className="error">{crud.error}</p>}
              <button className="primary" onClick={() => crud.save(s)}>Save</button>
              {s.id && <button onClick={() => crud.remove(s)}>Delete</button>}
            </div>
          </div>
          )}
        </div>
      )}
      {running && s?.id && (
        <RunScannerDialog scanner={crud.items.find((x) => x.id === s.id) ?? s} universes={universes}
                          codes={codes} locations={locations} onClose={() => setRunning(false)} />
      )}
    </TwoPane>
  );
}
