/** Data categories: team members and skills pick categories (not sources); each category's
 *  connections, enabled and in priority order, are set in Tools → Data sources. Scanners pick
 *  sources from the Scanners category. */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, Json } from "./api";
import { PricingIcon, PricingLegend } from "./Pricing";

export function useSources() {
  const [tools, setTools] = useState<Json[]>([]);
  const [caps, setCaps] = useState<Json[]>([]);
  const [status, setStatus] = useState<Record<number, Json>>({});
  useEffect(() => {
    api.get("/tools").then((ts) => setTools(ts.filter((t: Json) => t.kind !== "model")));
    api.get("/capabilities").then(setCaps);
    api.get("/tools-status").then((ss) => setStatus(Object.fromEntries(ss.map((x: Json) => [x.id, x]))));
  }, []);
  return { tools, caps, status };
}

export function useCategories() {
  const [cats, setCats] = useState<Json[]>([]);
  const [status, setStatus] = useState<Record<number, Json>>({});
  const reload = () => {
    api.get("/data-categories").then(setCats).catch(() => {});
    api.get("/tools-status").then((ss) => setStatus(Object.fromEntries(ss.map((x: Json) => [x.id, x])))).catch(() => {});
  };
  useEffect(reload, []);
  return { cats, status, reload };
}

/** Ready if any of the connection's sources in this category can be used now. */
export const entryReady = (e: Json, status: Record<number, Json>) =>
  e.sources.some((s: Json) => status[s.id]?.available);

/** A category's enabled connections in priority order, as a short line ("IBKR → Massive"). */
export function ConnectionOrder({ cat, status }: { cat: Json; status: Record<number, Json> }) {
  const on = (cat.connections ?? []).filter((e: Json) => e.enabled && e.connection_enabled);
  if (!on.length) return <span className="muted small">no connections switched on</span>;
  return (
    <span className="conn-order small">
      {on.map((e: Json, i: number) => (
        <span key={`${e.connection_id}:${e.tool_id}`} title={e.sources.map((s: Json) => s.name).join(", ")}>
          {i > 0 && <span className="muted"> → </span>}
          <span className={`dot ${entryReady(e, status) ? "ok" : "off"}`} /><PricingIcon pricing={e.pricing} />{e.name}
        </span>
      ))}
    </span>
  );
}

/** Pick data categories. Each shows its connections in priority order (set in Tools → Data sources). */
export default function CategoryPicker({ value, onChange, hint }: {
  value: string[]; onChange: (slugs: string[]) => void; hint?: string;
}) {
  const { cats, status } = useCategories();
  const toggle = (slug: string, on: boolean) => onChange(on ? [...value, slug] : value.filter((x) => x !== slug));
  return (
    <>
      <p className="muted small">
        Uses each category's connections in priority order (● ready · ○ not set up yet){hint ? ` · ${hint}` : ""}.
        Set the connections and their order in <Link to="/tools?tab=sources">Tools → Data sources</Link>.
      </p>
      <PricingLegend />
      <div className="category-picks">
        {cats.map((c) => (
          <label key={c.slug} className="category-pick" title={c.hint}>
            <input type="checkbox" checked={value.includes(c.slug)} onChange={(e) => toggle(c.slug, e.target.checked)} />
            <span className="category-pick-name">{c.label}</span>
            <ConnectionOrder cat={c} status={status} />
          </label>
        ))}
      </div>
    </>
  );
}

/** The sources a skill's categories give it, in order (for data notes). */
export function categoryTools(cats: Json[], slugs: string[]): number[] {
  const ids: number[] = [];
  for (const s of slugs) for (const id of cats.find((c) => c.slug === s)?.tool_ids ?? []) if (!ids.includes(id)) ids.push(id);
  return ids;
}

/** The notes of the given sources, as they'll be added to the prompt (shown in run dialogs). */
export function DataNotes({ ids }: { ids: number[] }) {
  const { tools, status } = useSources();
  const noted = ids.map((id) => tools.find((t) => t.id === id)).filter((t): t is Json => !!t && !!t.notes?.trim());
  if (!noted.length) return null;
  return (
    <div className="data-notes">
      <strong>Data notes</strong> <span className="muted small">(added to the prompt)</span>
      <ul>
        {noted.map((t) => (
          <li key={t.id}><PricingIcon pricing={status[t.id]?.pricing} /><strong>{t.name}:</strong> {t.notes}</li>
        ))}
      </ul>
    </div>
  );
}

/** What each source does for a scan, by kind of scan. */
const SCAN_ROLES: Record<string, Record<string, string>> = {
  rules: { technical_snapshot: "daily prices for each ticker (needed)", stock_list: "the stock list to scan (needed when scanning a list)" },
  ibkr: { ibkr_gw_scanner: "runs the scan (needed)", technical_snapshot: "adds indicator columns used by rules and sorting" },
};

/** A scanner's sources, picked from the Scanners category (its switched-on connections, in order). */
export function ScannerSources({ value, onChange, source }: { value: number[]; onChange: (ids: number[]) => void; source: string }) {
  const { cats, status } = useCategories();
  const cat = cats.find((c) => c.scanners);
  if (!cat) return null;
  const roles = SCAN_ROLES[source === "ibkr" ? "ibkr" : "rules"];
  const entries = (cat.connections ?? []).filter((e: Json) => e.enabled && e.connection_enabled);
  const toggle = (id: number, on: boolean) => onChange(on ? [...value, id] : value.filter((x) => x !== id));
  return (
    <>
      <label>Data sources <span className="muted small">· from the {cat.label} category</span></label>
      <div className="checks scan-sources">
        {entries.flatMap((e: Json) => e.sources.filter((s: Json) => s.enabled).map((s: Json) => (
          <label key={s.id} className={status[s.id] && !status[s.id].available ? "off" : ""}
                 title={status[s.id]?.reason ?? ""}>
            <input type="checkbox" checked={value.includes(s.id)} onChange={(ev) => toggle(s.id, ev.target.checked)} />
            <span className={`dot ${status[s.id]?.available ? "ok" : "off"}`} /><PricingIcon pricing={e.pricing} />{s.name}
            {roles[s.slug] && <span className="muted small"> · {roles[s.slug]}</span>}
          </label>
        )))}
      </div>
      <p className="muted small">
        {source === "ibkr" ? "Needs the IBKR scanner; Yahoo technical snapshot adds indicator columns."
          : "Needs Yahoo technical snapshot (daily prices), plus Stock lists when scanning a list."}{" "}
        Only sources switched on in <Link to="/tools?tab=sources">Tools → Data sources → {cat.label}</Link> are listed.
        Running a scanner only scans and shows the results: no AI model runs and nothing is charged.
      </p>
    </>
  );
}
