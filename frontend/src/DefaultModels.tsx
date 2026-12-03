/** The three default models (low, mid, high): not models themselves, but which real model each
 * points at. Skills, team members and sessions set to a default follow it. Shown in Settings and
 * at the top of Tools → Models. */
import { useEffect, useState } from "react";
import { api } from "./api";
import { useSettings } from "./settings";

const TIERS = [
  ["low", "model_low_id", "Low-level", "simple lookups and summaries"],
  ["mid", "model_mid_id", "Mid-level", "the everyday workhorse"],
  ["high", "model_high_id", "High-level", "hard reasoning and final answers"],
] as const;

export default function DefaultModels({ compact = false, onChanged }: { compact?: boolean; onChanged?: () => void }) {
  const { profile, save } = useSettings();
  const [models, setModels] = useState<any[]>([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { api.get<any[]>("/models").then(setModels).catch(() => {}); },
            [profile.model_low_id, profile.model_mid_id, profile.model_high_id]);

  async function pick(field: (typeof TIERS)[number][1], value: string) {
    setError(""); setStatus("");
    try {
      await save({ [field]: value ? Number(value) : null });
      setStatus("Saved"); setTimeout(() => setStatus(""), 2000);
      onChanged?.();
    } catch (e: any) { setError(e.message); }
  }

  return (
    <div className={compact ? "default-models compact" : "default-models"}>
      {TIERS.map(([tier, field, label, hint]) => {
        const current = models.find((m) => m.tier === tier);
        const target = models.find((m) => m.id === (profile[field] ?? current?.target_id));
        return (
          <div key={tier} className="default-model">
            <label>{label} <span className="muted small">· {hint}</span></label>
            <select value={profile[field] ?? current?.target_id ?? ""} onChange={(e) => pick(field, e.target.value)}>
              {models.filter((m) => !m.tier).map((m) => (
                <option key={m.id} value={m.id}>{m.provider_name}: {m.name}{m.available ? "" : " (not available)"}</option>
              ))}
            </select>
            {target && !target.available && <span className="error small">Not available: {target.local
              ? `${target.provider_name} isn't running` : `no API key (${target.key_env})`}</span>}
          </div>
        );
      })}
      {(status || error) && <p className={error ? "error small" : "muted small"}>{error || status}</p>}
    </div>
  );
}
