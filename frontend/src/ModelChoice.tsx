/** A model choice: a model and its effort, picked as one ("Claude Sonnet 5.5 · Medium").
 *
 * Every model picker (Research, Skills, Team, Default models) lists the same choices:
 * - Defaults: each default (low/mid/high) is one choice, its model at its own effort (set in Settings);
 * - each model at each effort level it offers (Tools → Models → Effort levels to offer);
 * - a model with no effort setting is one choice;
 * - for the Lead, also "· Auto" (Low, Medium or High per question).
 * Stored as { id: model tool id, effort }; effort null means the model's own default level (for a
 * default, the default's effort). See backend app/llm/choices.py. */
import { VENDOR_COLORS } from "./models";
import { Json } from "./api";

export type Choice = { id: number | null; effort: string | null };
export const NO_CHOICE: Choice = { id: null, effort: null };

export const LEVELS: Record<string, string> = {
  low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max", auto: "Auto",
};
export const levelLabel = (e: string | null | undefined) => (e ? LEVELS[e] ?? e : null);

export type ChoiceOption = {
  key: string; id: number; effort: string | null; label: string; short: string; group: string;
  model: Json; available: boolean; note?: string;
};

const keyOf = (c: Choice) => `${c.id ?? ""}:${c.effort ?? ""}`;
const short = (name: string) => name.replace(/^Claude /, "");
const TIER_SHORT: Record<string, string> = { low: "Low-level", mid: "Mid-level", high: "High-level" };
const autoOk = (m: Json) => ["low", "medium", "high"].every((lv) => (m.efforts_supported ?? []).includes(lv));

/** A choice as the pickers show it: a real model with no level gets its default level, if it offers one. */
export function normalize(models: Json[], c: Choice): Choice {
  const m = models.find((x) => x.id === c.id);
  if (!m || m.tier || c.effort) return c;
  const offered: string[] = m.efforts ?? [];
  if (!offered.length) return c;
  // No default level of its own (e.g. OpenAI: the vendor's default, which is Medium): shown as Medium.
  const level = offered.includes(m.default_effort) ? m.default_effort : offered.includes("medium") ? "medium" : offered[0];
  return { id: c.id, effort: level };
}

export function sameChoice(models: Json[], a: Choice, b: Choice): boolean {
  return keyOf(normalize(models, a)) === keyOf(normalize(models, b));
}

/** Every choice, grouped: defaults first, then each vendor's models at their offered levels. */
export function choiceOptions(models: Json[], { allowAuto = false, current, noDefaults = false }:
                              { allowAuto?: boolean; current?: Choice; noDefaults?: boolean } = {}): ChoiceOption[] {
  const out: ChoiceOption[] = [];
  for (const m of models) {
    if (noDefaults && m.tier) continue;
    const available = !!m.available;
    if (m.tier) {
      const target = m.target_name ?? "not set";
      const lv = levelLabel(m.effort);
      const base = `Default: ${TIER_SHORT[m.tier]?.toLowerCase() ?? m.tier} (${short(target)}${lv ? ` · ${lv}` : ""})`;
      out.push({ key: keyOf({ id: m.id, effort: null }), id: m.id, effort: null, label: base, group: "Defaults (set in Settings)",
                 short: `${TIER_SHORT[m.tier] ?? "Default"} · ${short(target)}${lv ? ` · ${lv}` : ""}`, model: m, available });
      if (allowAuto && autoOk(m)) {
        out.push({ key: keyOf({ id: m.id, effort: "auto" }), id: m.id, effort: "auto", group: "Defaults (set in Settings)",
                   label: `Default: ${TIER_SHORT[m.tier]?.toLowerCase()} (${short(target)}) · Auto`,
                   short: `${TIER_SHORT[m.tier] ?? "Default"} · ${short(target)} · Auto`, model: m, available });
      }
      continue;
    }
    const offered: string[] = m.efforts ?? [];
    const levels: (string | null)[] = offered.length ? [...offered] : [null];
    if (allowAuto && offered.length && autoOk(m)) levels.push("auto");
    for (const lv of levels) {
      const l = levelLabel(lv);
      out.push({ key: keyOf({ id: m.id, effort: lv }), id: m.id, effort: lv, group: m.provider_name,
                 label: `${m.name}${l ? ` · ${l}` : ""}`, short: `${short(m.name)}${l ? ` · ${l}` : ""}`, model: m, available,
                 note: !offered.length && m.effort_support === "none" ? "no effort setting" : undefined });
    }
  }
  // A saved choice that's no longer offered (a level unticked in Tools) still shows, so it isn't lost silently.
  if (current?.id != null) {
    const c = normalize(models, current);
    const m = models.find((x) => x.id === c.id);
    if (m && !out.some((o) => o.key === keyOf(c))) {
      const l = levelLabel(c.effort);
      out.push({ key: keyOf(c), id: m.id, effort: c.effort, group: m.tier ? "Defaults (set in Settings)" : m.provider_name,
                 label: `${m.name}${l ? ` · ${l}` : ""} (not offered)`, short: `${short(m.name)}${l ? ` · ${l}` : ""}`,
                 model: m, available: !!m.available });
    }
  }
  return out;
}

/** How a choice reads in a button or summary, e.g. "Sonnet 5.5 · Medium". */
export function choiceLabel(models: Json[], c: Choice, { long = false, allowAuto = true } = {}): string | null {
  if (c.id == null) return null;
  const o = choiceOptions(models, { allowAuto, current: c }).find((x) => x.key === keyOf(normalize(models, c)));
  return o ? (long ? o.label : o.short) : null;
}

export function groupOptions(options: ChoiceOption[]): [string, ChoiceOption[]][] {
  const groups = new Map<string, ChoiceOption[]>();
  for (const o of options) groups.set(o.group, [...(groups.get(o.group) ?? []), o]);
  return [...groups.entries()];
}

/** A dropdown of model + effort choices. `nullLabel` adds a "not set here" choice (value { id: null }). */
export default function ModelChoiceSelect({ models, value, onChange, allowAuto = false, nullLabel, onlyAvailable = false,
                                            noDefaults = false, label, hint }: {
  models: Json[]; value: Choice; onChange: (c: Choice) => void; allowAuto?: boolean; nullLabel?: string;
  onlyAvailable?: boolean; noDefaults?: boolean; label?: string; hint?: string;
}) {
  const options = choiceOptions(models, { allowAuto, current: value, noDefaults })
    .filter((o) => !onlyAvailable || o.available || (o.id === value.id));
  const selected = value.id == null ? ":" : keyOf(normalize(models, value));
  const color = VENDOR_COLORS[models.find((m) => m.id === value.id)?.provider] ?? "var(--accent)";
  return (
    <>
      {label && <label>{label}{hint && <span className="muted small"> · {hint}</span>}</label>}
      <select className="model-select" style={{ borderLeftColor: color }} value={selected}
              onChange={(e) => {
                if (e.target.value === ":") return onChange(NO_CHOICE);
                const o = options.find((x) => x.key === e.target.value);
                if (o) onChange({ id: o.id, effort: o.effort });
              }}>
        {nullLabel != null && <option value=":">{nullLabel}</option>}
        {groupOptions(options).map(([group, list]) => (
          <optgroup key={group} label={group}>
            {list.map((o) => (
              <option key={o.key} value={o.key}>
                {o.label}{o.note ? ` (${o.note})` : ""}{o.available ? "" : o.model.tier ? " — not available"
                  : o.model.local ? ` — ${o.model.provider_name} isn't running` : ` — no API key (${o.model.key_env})`}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
    </>
  );
}
