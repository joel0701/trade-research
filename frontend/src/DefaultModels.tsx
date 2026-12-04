/** The three default models (low, mid, high): not models themselves, but which real model each
 * points at. Skills, team members and sessions set to a default follow it. Shown in Settings and
 * at the top of Tools → Models. */
import { useEffect, useState } from "react";
import { api } from "./api";
import { useSettings } from "./settings";
import ModelChoiceSelect, { Choice } from "./ModelChoice";

const TIERS = [
  ["low", "model_low_id", "model_low_effort", "Default Low Model", "simple lookups and summaries"],
  ["mid", "model_mid_id", "model_mid_effort", "Default Medium Model", "the everyday workhorse"],
  ["high", "model_high_id", "model_high_effort", "Default High Model", "hard reasoning and final answers"],
] as const;

export default function DefaultModels({ compact = false, onChanged }: { compact?: boolean; onChanged?: () => void }) {
  const { profile, save } = useSettings();
  const [models, setModels] = useState<any[]>([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { api.get<any[]>("/models").then(setModels).catch(() => {}); },
            [profile.model_low_id, profile.model_mid_id, profile.model_high_id,
             profile.model_low_effort, profile.model_mid_effort, profile.model_high_effort]);

  async function pick(field: string, effortField: string, c: Choice) {
    setError(""); setStatus("");
    try {
      await save({ [field]: c.id, [effortField]: c.effort });
      setStatus("Saved"); setTimeout(() => setStatus(""), 2000);
      onChanged?.();
    } catch (e: any) { setError(e.message); }
  }

  return (
    <div className={compact ? "default-models compact" : "default-models"}>
      {TIERS.map(([tier, field, effortField, label, hint]) => {
        const current = models.find((m) => m.tier === tier);
        const target = models.find((m) => m.id === (profile[field] ?? current?.target_id));
        return (
          <div key={tier} className="default-model">
            <label>{label} <span className="muted small">· {hint}</span></label>
            <ModelChoiceSelect models={models} noDefaults
                               value={{ id: profile[field] ?? current?.target_id ?? null, effort: profile[effortField] ?? null }}
                               onChange={(c) => pick(field, effortField, c)} />
            {target && !target.available && <span className="error small">Not available: {target.local
              ? `${target.provider_name} isn't running` : `no API key (${target.key_env})`}</span>}
          </div>
        );
      })}
      {(status || error) && <p className={error ? "error small" : "muted small"}>{error || status}</p>}
    </div>
  );
}
