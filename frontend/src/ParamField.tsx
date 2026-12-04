/** One skill input in a run form: a text box, or a dropdown when the input lists "options"
 * (e.g. {"name": "depth", "label": "Analysis depth", "options": ["Quick", "Deep Scan"], "default": "Quick"}).
 * An optional "help" line is shown under it. */
import { Json } from "./api";

export function paramOptions(p: Json): string[] {
  return Array.isArray(p?.options) ? p.options.map((o: unknown) => String(o).trim()).filter(Boolean) : [];
}

/** The value a run form starts with: the default, or the first option for a dropdown. */
export function initialValue(p: Json): string {
  const opts = paramOptions(p);
  const d = String(p?.default ?? "");
  return opts.length && !opts.includes(d) ? opts[0] : d;
}

export function initialValues(params: Json[] | undefined): Record<string, string> {
  return Object.fromEntries((params ?? []).map((p) => [p.name, initialValue(p)]));
}

export default function ParamField({ p, value, onChange, autoFocus = false }: {
  p: Json; value: string; onChange: (v: string) => void; autoFocus?: boolean;
}) {
  const opts = paramOptions(p);
  return (
    <>
      {opts.length ? (
        <select autoFocus={autoFocus} value={value} onChange={(e) => onChange(e.target.value)}>
          {opts.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : (
        <input autoFocus={autoFocus} value={value} placeholder={p.default || ""} onChange={(e) => onChange(e.target.value)} />
      )}
      {p.help && <span className="muted small param-help">{p.help}</span>}
    </>
  );
}
