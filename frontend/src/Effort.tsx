import { Json } from "./api";

/** Effort levels, as the backend accepts them (app/llm/effort.py). */
export const EFFORTS: [string, string][] = [
  ["low", "Low"], ["medium", "Medium"], ["high", "High"], ["xhigh", "Extra high"], ["max", "Max"],
];

export const effortLabel = (e: string | null | undefined) =>
  e === "auto" ? "Auto" : EFFORTS.find(([v]) => v === e)?.[1] ?? null;

/** What a model's own effort amounts to, for "use the model's setting" choices. */
export function modelEffortText(m: Json | undefined): string {
  if (!m) return "the model's setting";
  if (m.effort_support === "none") return `${m.name}: its vendor takes no effort setting`;
  return `${m.name}: ${effortLabel(m.effort) ?? "vendor default"}`;
}

/** A note on how a model's vendor handles effort (Claude takes every level; others less or none). */
export function effortSupportNote(m: Json | undefined): string | null {
  if (!m || m.effort_support === "full") return null;
  if (m.effort_support === "mapped") return "This vendor takes Low, Medium or High: Extra high and Max are sent as High.";
  return "This model's vendor takes no effort setting, so it's ignored.";
}

/** A dropdown for an effort level. The empty choice (null) means "not set here": `inheritLabel` says what applies then.
 *  `auto` adds "Auto (per question)", which the backend accepts for the Lead Analyst only. */
export default function EffortSelect({ value, onChange, inheritLabel, label = "Effort", hint, auto = false }: {
  value: string | null | undefined; onChange: (v: string | null) => void;
  inheritLabel: string; label?: string; hint?: string; auto?: boolean;
}) {
  return (
    <>
      <label>{label}{hint && <span className="muted small"> · {hint}</span>}</label>
      <select value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
        <option value="">{inheritLabel}</option>
        {(auto || value === "auto") && <option value="auto">Auto (per question: Low, Medium or High)</option>}
        {EFFORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </>
  );
}
