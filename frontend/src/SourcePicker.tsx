/** Data access for team members and skills: any provider (the analyst picks what fits each question), or
 *  only providers offering some data categories. Providers, their plans and the categories are set in
 *  Tools → Providers. Scanners pick their sources from those offering Scanners & stock lists. */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, Json } from "./api";
import { PricingIcon } from "./Pricing";

export const FRESH: Record<string, string> = { realtime: "real-time", delayed: "delayed", eod: "end of day" };
/** Provider cost -> the cost icon (free, account, paid). */
export const costIcon = (cost: string) => (cost === "free" ? "free" : cost === "account" ? "account" : "paid");

export function useSources() {
  const [tools, setTools] = useState<Json[]>([]);
  const [status, setStatus] = useState<Record<number, Json>>({});
  useEffect(() => {
    api.get("/tools").then((ts) => setTools(ts.filter((t: Json) => t.kind !== "model"))).catch(() => {});
    api.get("/tools-status").then((ss) => setStatus(Object.fromEntries(ss.map((x: Json) => [x.id, x])))).catch(() => {});
  }, []);
  return { tools, status };
}

export function useCategories() {
  const [cats, setCats] = useState<Json[]>([]);
  const reload = () => { api.get("/data-categories").then(setCats).catch(() => {}); };
  useEffect(reload, []);
  return { cats, reload };
}

/** Categories by group, in order. */
export function grouped(cats: Json[]): [string, Json[]][] {
  const out: [string, Json[]][] = [];
  for (const c of cats) {
    const g = out.find(([name]) => name === c.group);
    if (g) g[1].push(c); else out.push([c.group, [c]]);
  }
  return out;
}

/** The providers offering a category, e.g. "★IBKR (real-time) · Massive (end of day)". */
export function ProviderList({ cat }: { cat: Json }) {
  if (!cat.providers?.length) return <span className="muted small">no provider offers this on your plans</span>;
  return (
    <span className="prov-list small">
      {cat.providers.map((p: Json, i: number) => (
        <span key={p.id} title={p.preferred ? "Preferred for this data" : ""}>
          {i > 0 && <span className="muted"> · </span>}
          <PricingIcon pricing={costIcon(p.cost)} />{p.preferred && <span className="pref-star">★</span>}{p.name}
          {p.freshness && <span className={`fresh fresh-${p.freshness}`}>{FRESH[p.freshness]}</span>}
        </span>
      ))}
    </span>
  );
}

/** Any provider, or only those offering the ticked categories. value [] = any. */
export default function CategoryPicker({ value, onChange, anyLabel }: {
  value: string[]; onChange: (slugs: string[]) => void; anyLabel?: string;
}) {
  const { cats } = useCategories();
  const [limited, setLimited] = useState(value.length > 0);
  useEffect(() => { if (value.length) setLimited(true); }, [value.length]);
  const toggle = (slug: string, on: boolean) => onChange(on ? [...value, slug] : value.filter((x) => x !== slug));
  return (
    <div className="data-access">
      <label className="inline radio">
        <input type="radio" checked={!limited} onChange={() => { setLimited(false); onChange([]); }} />
        {anyLabel ?? "Any provider"} <span className="muted small">· picks the providers that fit each question (recommended)</span>
      </label>
      <label className="inline radio">
        <input type="radio" checked={limited} onChange={() => setLimited(true)} />
        Only providers offering these categories
      </label>
      {limited && (
        <>
          <div className="category-groups">
            {grouped(cats).map(([group, cs]) => (
              <div key={group} className="category-group">
                <div className="category-group-name">{group}</div>
                {cs.map((c) => (
                  <label key={c.slug} className="category-pick" title={c.hint}>
                    <input type="checkbox" checked={value.includes(c.slug)} onChange={(e) => toggle(c.slug, e.target.checked)} />
                    <span className="category-pick-name">{c.label}</span>
                    <ProviderList cat={c} />
                  </label>
                ))}
              </div>
            ))}
          </div>
          {value.length === 0 && <p className="muted small">Tick at least one category; with none ticked, any provider is used.</p>}
        </>
      )}
      <p className="muted small">Plans, preferences and what each provider offers are set in{" "}
        <Link to="/tools?tab=providers">Tools → Providers</Link>.</p>
    </div>
  );
}

/** The sources a skill's categories give it (for data notes). */
export function categoryTools(cats: Json[], slugs: string[]): number[] {
  const ids: number[] = [];
  for (const s of slugs) for (const id of cats.find((c) => c.slug === s)?.tool_ids ?? []) if (!ids.includes(id)) ids.push(id);
  return ids;
}

/** The notes of the given sources, as they'll be added to the prompt (shown in run dialogs). */
export function DataNotes({ ids }: { ids: number[] }) {
  const { tools } = useSources();
  const noted = ids.map((id) => tools.find((t) => t.id === id)).filter((t): t is Json => !!t && !!t.notes?.trim());
  if (!noted.length) return null;
  return (
    <div className="data-notes">
      <strong>Data notes</strong> <span className="muted small">(added to the prompt)</span>
      <ul>
        {noted.map((t) => <li key={t.id}><strong>{t.name}:</strong> {t.notes}</li>)}
      </ul>
    </div>
  );
}

/** What each source does for a scan, by kind of scan. */
const SCAN_ROLES: Record<string, Record<string, string>> = {
  rules: { technical_snapshot: "daily prices for each ticker (needed)", stock_list: "the stock list to scan (needed when scanning a list)" },
  ibkr: { ibkr_gw_scanner: "runs the scan (needed)", technical_snapshot: "adds indicator columns used by rules and sorting" },
};

/** A scanner's sources: those offering Scanners & stock lists, from switched-on providers. */
export function ScannerSources({ value, onChange, source }: { value: number[]; onChange: (ids: number[]) => void; source: string }) {
  const { cats } = useCategories();
  const { tools, status } = useSources();
  const cat = cats.find((c) => c.slug === "scanners");
  if (!cat) return null;
  const roles = SCAN_ROLES[source === "ibkr" ? "ibkr" : "rules"];
  const toggle = (id: number, on: boolean) => onChange(on ? [...value, id] : value.filter((x) => x !== id));
  const listed: Json[] = cat.tool_ids.map((id: number) => tools.find((t) => t.id === id)).filter(Boolean);
  return (
    <>
      <label>Data sources <span className="muted small">· those offering {cat.label}</span></label>
      <div className="checks scan-sources">
        {listed.map((t) => (
          <label key={t.id} className={status[t.id] && !status[t.id].available ? "off" : ""} title={status[t.id]?.reason ?? ""}>
            <input type="checkbox" checked={value.includes(t.id)} onChange={(ev) => toggle(t.id, ev.target.checked)} />
            <span className={`dot ${status[t.id]?.available ? "ok" : "off"}`} /><PricingIcon pricing={status[t.id]?.pricing} />{t.name}
            {roles[t.slug] && <span className="muted small"> · {roles[t.slug]}</span>}
          </label>
        ))}
      </div>
      <p className="muted small">
        {source === "ibkr" ? "Needs the IBKR scanner; Yahoo technical snapshot adds indicator columns."
          : "Needs Yahoo technical snapshot (daily prices), plus Stock lists when scanning a list."}{" "}
        Only providers switched on in <Link to="/tools?tab=providers">Tools → Providers</Link> are listed.
        Running a scanner only scans and shows the results: no AI model runs and nothing is charged.
      </p>
    </>
  );
}
