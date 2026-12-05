import { useEffect, useState } from "react";
import { api, Json } from "../api";
import { Field, MasterDetail, Toggle, useCrud } from "../admin";
import CategoryPicker from "../SourcePicker";
import ModelChoiceSelect, { FinalEffortSelect, realModel } from "../ModelChoice";

/** The team: the Lead Analyst and the specialists it consults (stored as "roles" in the database). */
export default function Team() {
  const crud = useCrud("/team");
  const [models, setModels] = useState<Json[]>([]);
  useEffect(() => { api.get("/models").then(setModels); }, []);

  return (
    <MasterDetail title="Team" crud={crud}
      groups={[{ key: "lead", label: "Lead Analyst", match: (r) => !!r.is_lead },
               { key: "specialists", label: "Specialists", match: (r) => !r.is_lead }]}
      blank={{ slug: "", name: "", description: "", is_lead: false, model_tool_id: models[0]?.id ?? null,
               system_prompt: "", categories: [], max_iterations: 12, effort: null, run_after_team: false, enabled: true }}>
      {(r, set) => (
        <>
          <Field label="Name" value={r.name} onChange={(name) => set({ name })} />
          <Field label="Slug (the Lead calls it as consult_<slug>)" value={r.slug} onChange={(slug) => set({ slug })} />
          <Field label="Description (tells the Lead when to consult this specialist)" value={r.description}
                 onChange={(description) => set({ description })} multiline rows={2} />
          <ModelChoiceSelect models={models} value={{ id: r.model_tool_id ?? null, effort: r.effort ?? null }}
                             onChange={(c) => {
                               // A final level the new model doesn't take is dropped (it would be refused on save).
                               const keep = r.final_effort && (realModel(models, c.id)?.efforts_supported ?? []).includes(r.final_effort);
                               set({ model_tool_id: c.id, effort: c.effort, final_effort: keep ? r.final_effort : null });
                             }} allowAuto={!!r.is_lead}
                             label="Model and effort" />
          {models.find((m) => m.id === r.model_tool_id && !m.available) && (
            <p className="error small">This model isn't available (no API key in .env, or its local server isn't running),
              so this member will fail until it is.</p>
          )}
          <p className="muted small" style={{ marginTop: 2 }}>
            Each model is listed at the effort levels it offers (set in Tools → Models); higher effort is more thorough,
            slower and costs more. A default uses the model and effort set in Settings → Default models.
            {r.is_lead ? " Auto picks Low, Medium or High for each question from how much it asks; the trace shows the level used. A skill can set its own model for its run." : ""}
          </p>
          {r.is_lead && (
            <FinalEffortSelect models={models} choice={{ id: r.model_tool_id ?? null, effort: r.effort ?? null }}
                               value={r.final_effort ?? null} onChange={(final_effort) => set({ final_effort })} />
          )}
          <Field label="System prompt" value={r.system_prompt} onChange={(system_prompt) => set({ system_prompt })} multiline rows={8} />
          <label>Data categories it can use</label>
          <CategoryPicker value={r.categories ?? []} onChange={(categories) => set({ categories })}
                          hint="sources that aren't ready are skipped" />
          <label>Max tool-use iterations per run</label>
          <input type="number" value={r.max_iterations} onChange={(e) => set({ max_iterations: Number(e.target.value) })} />
          <Toggle label="Lead Analyst (only one member should be the Lead)" value={r.is_lead} onChange={(is_lead) => set({ is_lead })} />
          {!r.is_lead && (
            <>
              <Toggle label="Run after the other specialists and build on their findings"
                      value={!!r.run_after_team} onChange={(run_after_team) => set({ run_after_team })} />
              <p className="muted small" style={{ marginTop: 2 }}>
                When the Lead consults this member alongside others, it waits for their reports and gets them with
                its question, e.g. a strategy built on the technical and volatility findings. Slower: it no longer
                runs at the same time as them.
              </p>
            </>
          )}
          <Toggle label="Enabled" value={r.enabled} onChange={(enabled) => set({ enabled })} />
        </>
      )}
    </MasterDetail>
  );
}
