import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, Json } from "../api";
import { Field, JsonField, Toggle, useCrud } from "../admin";
import { Dialog, errorText, Section, TwoPane, useDraft } from "../TwoPane";
import { Chip, Database, Gear, Prompt, Radar, Sparkles } from "../icons";
import CategoryPicker, { categoryTools, DataNotes, useCategories } from "../SourcePicker";
import SummaryCard, { DetailTabs, useDetailTab } from "../SummaryCard";
import ParamField, { initialValue, initialValues, paramOptions } from "../ParamField";
import ModelChoiceSelect, { Choice, choiceLabel, sameChoice } from "../ModelChoice";

const BLANK = { slug: "", name: "New skill", description: "", prompt_template: "", lead_model_tool_id: null, effort: null, categories: [],
                params: [{ name: "ticker", label: "Ticker", default: "" }], tool_ids: [], screener_id: null, summary: "", enabled: true };

/** Overview: what you fill in when running, the model, and the summary of the approach and output. */
function SkillOverview({ skill, models, leadDefault, scanners, onSaveSummary }: {
  skill: Json; models: Json[]; leadDefault: string; scanners: Json[]; onSaveSummary: (summary: string) => Promise<unknown>;
}) {
  const { cats } = useCategories();
  const scanner = scanners.find((x) => x.id === skill.screener_id);
  const model = models.find((m) => m.id === skill.lead_model_tool_id);
  const modelText = model && choiceLabel(models, { id: model.id, effort: skill.effort ?? null }, { long: true });
  const params: Json[] = skill.params ?? [];
  const sources = (skill.categories ?? []).map((s: string) => cats.find((c) => c.slug === s)?.label).filter(Boolean);
  return (
    <div className="overview invest-bg">
      <div className="overview-grid">
        <section className="card">
          <h3>Inputs</h3>
          {scanner && (
            <p className="overview-line"><span className="badge badge-scan">Scanner</span> Evaluates the results of
              <strong> {scanner.name}</strong>, which runs first (no AI model, no cost).</p>
          )}
          {params.length ? (
            <table className="inputs-table">
              <thead><tr><th>You fill in</th><th>Default</th></tr></thead>
              <tbody>
                {params.map((p) => (
                  <tr key={p.name}><td>{p.label ?? p.name} <code className="muted small">{`{${p.name}}`}</code>
                      {paramOptions(p).length > 0 && <div className="small">Choose: {paramOptions(p).join(" / ")}</div>}
                      {p.help && <div className="muted small">{p.help}</div>}</td>
                    <td>{initialValue(p) || <span className="muted">none</span>}</td></tr>
                ))}
              </tbody>
            </table>
          ) : <p className="muted">{scanner ? "Nothing else to fill in." : "Nothing to fill in: it runs as is."}</p>}
        </section>
        <section className="card">
          <h3>Model</h3>
          <p className="overview-line"><strong>{model ? modelText : `Research default: ${(leadDefault || "the Lead Analyst's model").replace(/^Default:\s*/, "")}`}</strong>
            {model && !model.available && <span className="error small"> · not available</span>}</p>
          <p className="muted small">Writes the skill's answer. Follow-up questions use the Research default. You can pick
            another model when you run it.</p>
          <p className="muted small">Data: {sources.length ? sources.join(", ") : "the full team's data categories"}.</p>
        </section>
      </div>
      <SummaryCard kind="skill" item={skill} onSave={onSaveSummary} />
    </div>
  );
}

function RunSkillDialog({ skill, models, leadDefault, lead, scanners, onClose }: {
  skill: Json; models: Json[]; leadDefault: string; lead: Choice; scanners: Json[]; onClose: () => void;
}) {
  const scanner = scanners.find((x) => x.id === skill.screener_id);
  const modelName = (id: number | null | undefined) => models.find((m) => m.id === id)?.name ?? `Research default (${leadDefault || "Lead Analyst's model"})`;
  const { cats } = useCategories();
  const navigate = useNavigate();
  const [values, setValues] = useState<Record<string, string>>(() => initialValues(skill.params));
  // Starts on the skill's own model, else the Research default model itself (no separate "default" entry).
  const [model, setModel] = useState<Choice>(skill.lead_model_tool_id
    ? { id: skill.lead_model_tool_id, effort: skill.effort ?? null } : lead);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const missing = (skill.params ?? []).filter((p: Json) => !String(values[p.name] ?? "").trim());

  async function run() {
    setRunning(true); setError("");
    try {
      // The Research default with no model of the skill's own: send none, so follow-ups keep using the default.
      const pick = !skill.lead_model_tool_id && sameChoice(models, model, lead) ? null : model;
      const r = await api.post(`/skills/${skill.id}/run`, { params: values, lead_model_tool_id: pick?.id ?? null,
                                                           lead_effort: pick?.effort ?? null });
      navigate(`/research/${r.session_id}`, { state: { autoSend: r.prompt, hidden: !!r.hidden } });
    } catch (e: any) { setError(errorText(e)); setRunning(false); }
  }

  return (
    <Dialog title={`Run: ${skill.name}`} onClose={onClose} tone="blue" icon={<Sparkles />}
            subtitle={skill.description || (scanner ? `Evaluates ${scanner.name} results` : "Skill")}>
      {scanner && (
        <ol className="stages">
          <li className="tone-green"><span>Scan (no AI)</span><strong>{scanner.name}</strong></li>
          <li className="tone-blue"><span>Skill evaluation</span><strong>model below</strong></li>
          <li className="tone-purple"><span>Follow-ups</span><strong>{modelName(null)}</strong></li>
        </ol>
      )}
      <form onSubmit={(e) => { e.preventDefault(); if (!missing.length) run(); }}>
        {(skill.params ?? []).map((p: Json, i: number) => (
          <div key={p.name}>
            <label>{p.label ?? p.name}</label>
            <ParamField p={p} autoFocus={i === 0} value={values[p.name] ?? ""}
                        onChange={(v) => setValues({ ...values, [p.name]: v })} />
          </div>
        ))}
        <ModelChoiceSelect models={models} value={model} onChange={setModel} label="Model for this run" onlyAvailable
                           hint="follow-up questions use the Research default" />
        <DataNotes ids={categoryTools(cats, skill.categories ?? [])} />
        {error && <p className="error">{error}</p>}
        <div className="actions">
          <button className="primary" disabled={running || missing.length > 0}>
            {running ? "Starting…" : "Run"}
          </button>
          <button type="button" onClick={onClose}>Cancel</button>
          {missing.length > 0 && <span className="muted small">Fill in: {missing.map((p: Json) => p.label ?? p.name).join(", ")}</span>}
        </div>
      </form>
    </Dialog>
  );
}

export default function Skills() {
  const crud = useCrud("/skills");
  const { draft, set } = useDraft(crud.selected);
  const [models, setModels] = useState<Json[]>([]);
  const [leadDefault, setLeadDefault] = useState("");
  const [lead, setLead] = useState<Choice>({ id: null, effort: null });
  const [running, setRunning] = useState(false);
  const [scanners, setScanners] = useState<Json[]>([]);
  const [tab, setTab] = useDetailTab("skills.tab");

  useEffect(() => {
    api.get("/models").then(setModels);
    api.get("/screeners").then(setScanners);
    api.get("/team").then((rs) => {
      const l = rs.find((r: Json) => r.is_lead);
      const choice = { id: l?.model_tool_id ?? null, effort: l?.effort ?? null };
      setLead(choice);
      api.get("/models").then((ms) => setLeadDefault(choiceLabel(ms, choice) ?? ""));
    });
  }, []);
  // Open the first skill when the page loads.
  useEffect(() => { if (!crud.selected && crud.items.length) crud.setSelected(crud.items[0]); }, [crud.items]);

  return (
    <TwoPane title="Skills" panelKey="skills" items={crud.items} selectedId={crud.selected?.id}
             onSelect={crud.setSelected} onNew={() => { crud.setSelected(structuredClone(BLANK)); setTab("config"); }}>
      {!draft ? <p className="muted">Select a skill, or create one with + New.</p> : (
        <div className="detail">
          <div className="detail-head">
            <div>
              <h2>{draft.name || "Untitled skill"}</h2>
              {draft.description && <p className="muted">{draft.description}</p>}
            </div>
            <button className="primary run-btn" disabled={!draft.id || !draft.enabled}
                    title={!draft.id ? "Save the skill first" : !draft.enabled ? "Enable the skill to run it" : "Run this skill"}
                    onClick={() => setRunning(true)}>▶ Run</button>
          </div>
          <DetailTabs tab={tab} onChange={setTab} />
          {tab === "overview" ? (
            <SkillOverview skill={draft} models={models} leadDefault={leadDefault} scanners={scanners}
                           onSaveSummary={async (summary) => {
                             if (!(await crud.save({ ...draft, summary }))) throw new Error("Couldn't save the summary.");
                           }} />
          ) : (
          <div className="cfg-stack">
            <Section tone="blue" icon={<Gear />} title="Setup">
              <Field label="Name" value={draft.name} onChange={(name) => set({ name })} />
              <div className="grid-2">
                <div><Field label="Slug (unique id)" value={draft.slug} onChange={(slug) => set({ slug })} /></div>
                <div><Field label="Description" value={draft.description} onChange={(description) => set({ description })} /></div>
              </div>
              <Toggle label="Enabled" value={draft.enabled} onChange={(enabled) => set({ enabled })} />
            </Section>
            <Section tone="amber" icon={<Radar />} title="Scanner input" hint="optional">
              <select value={draft.screener_id ?? ""} onChange={(e) => set({ screener_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">None: the prompt runs on its own</option>
                {scanners.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
              <p className="muted small">{draft.screener_id
                ? "Running the skill runs this scan first (no AI model). The prompt below then evaluates the results with the skill's model."
                : "Pick a scanner to have this skill evaluate its results."}</p>
            </Section>
            <Section tone="purple" icon={<Prompt />} title="Prompt"
                     hint={draft.screener_id ? "how to evaluate the scanner's results" : "use {field} placeholders"}>
              <Field label="Prompt template" value={draft.prompt_template}
                     onChange={(prompt_template) => set({ prompt_template })} multiline rows={7} />
              <JsonField label='Fields asked for when running: [{"name", "label", "default"}], plus optional "options": [...] for a dropdown and "help"' value={draft.params}
                         onChange={(params) => set({ params })} rows={6} />
            </Section>
            <Section tone="green" icon={<Chip />} title="Model" hint="follow-up questions use the Research default">
              <ModelChoiceSelect models={models} value={{ id: draft.lead_model_tool_id ?? null, effort: draft.effort ?? null }}
                                 onChange={(c) => set({ lead_model_tool_id: c.id, effort: c.effort })}
                                 label="Model and effort the skill runs with"
                                 nullLabel={`Research default (${leadDefault || "Lead Analyst's model"})`} />
              <p className="muted small">Higher effort: more thorough, slower and costs more. Low suits quick lookups;
                High or above suits multi-step analyses. Specialists keep their own settings, and follow-up questions use
                the Research default.</p>
            </Section>
            <Section tone="teal" icon={<Database />} title="Data categories" hint="for the skill's run only">
              <p className="muted small">
                The skill's run uses only these categories' sources, in each category's priority order, and the sources'
                notes (limits such as a fixed lookback) are added to the prompt as a callout. Follow-up questions use the
                full team.
                {(draft.categories ?? []).length === 0 && <strong> None chosen: the full team's categories are used.</strong>}
              </p>
              <CategoryPicker value={draft.categories ?? []} onChange={(categories) => set({ categories })} />
            </Section>
            <div className="cfg-actions">
              {crud.error && <p className="error">{crud.error}</p>}
              <button className="primary" onClick={() => crud.save(draft)}>Save</button>
              {draft.id && <button onClick={() => crud.remove(draft)}>Delete</button>}
            </div>
          </div>
          )}
        </div>
      )}
      {running && draft?.id && (
        <RunSkillDialog skill={crud.items.find((s) => s.id === draft.id) ?? draft} models={models}
                        leadDefault={leadDefault} lead={lead} scanners={scanners} onClose={() => setRunning(false)} />
      )}
    </TwoPane>
  );
}
