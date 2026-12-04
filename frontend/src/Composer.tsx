/** Chat composer: text box with a toolbar for model choice, attachments and skills. */
import { useEffect, useRef, useState } from "react";
import { AttachmentInfo, Json, uploadAttachment } from "./api";
import { ArrowUp, Check, Chevron, Close, FileIcon, ModelMark, Paperclip, Sparkles, StopSquare } from "./icons";
import { ModelInfo, VENDOR_COLORS } from "./models";
import { Choice, choiceOptions, groupOptions, normalize, sameChoice } from "./ModelChoice";
import ParamField, { initialValues } from "./ParamField";

export type ModelTool = ModelInfo;

type Pending = { key: string; name: string; info?: AttachmentInfo; error?: string };
/** An unsent question: its text and the files already uploaded for it. */
export type Draft = { text: string; files: { key: string; name: string; info: AttachmentInfo }[] };

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.gif,.webp,.txt,.md,.markdown,.csv,.tsv,.json,.xml,.html,.htm,.log,.yaml,.yml";

export function usePopover() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("mousedown", close); window.removeEventListener("keydown", key); };
  }, [open]);
  return { open, setOpen, ref };
}

function SkillsMenu({ skills, onRun }: { skills: Json[]; onRun: (skill: Json, params: Record<string, string>) => Promise<void> }) {
  const pop = usePopover();
  const [chosen, setChosen] = useState<Json | null>(null);
  const [params, setParams] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);

  function pick(s: Json) {
    setChosen(s);
    setError("");
    setParams(initialValues(s.params));
  }
  async function run() {
    if (!chosen) return;
    setRunning(true); setError("");
    try { await onRun(chosen, params); pop.setOpen(false); setChosen(null); }
    catch (e: any) { setError(e.message); }
    finally { setRunning(false); }
  }

  return (
    <div className="pop-anchor" ref={pop.ref}>
      <button type="button" className="tool-btn" onClick={() => { pop.setOpen(!pop.open); setChosen(null); }}>
        <Sparkles /> <span className="tool-label">Skills</span>
      </button>
      {pop.open && (
        <div className="popover up">
          {!chosen ? (
            <>
              <div className="pop-title">Run a skill <span className="muted">· opens a new session</span></div>
              {skills.length === 0 && <div className="muted pop-item">No skills enabled.</div>}
              {skills.map((s) => (
                <button key={s.id} className="pop-item" onClick={() => pick(s)}>
                  <strong>{s.name}</strong>
                  <span className="muted">{s.description}</span>
                </button>
              ))}
            </>
          ) : (
            <form className="skill-form" onSubmit={(e) => { e.preventDefault(); run(); }}>
              <div className="pop-title">
                <button type="button" className="link" onClick={() => setChosen(null)}>←</button> {chosen.name}
              </div>
              {chosen.params.map((p: Json, i: number) => (
                <label key={p.name}>{p.label ?? p.name}
                  <ParamField p={p} autoFocus={i === 0} value={params[p.name] ?? ""}
                              onChange={(v) => setParams({ ...params, [p.name]: v })} />
                </label>
              ))}
              {error && <div className="error">{error}</div>}
              <button className="primary" disabled={running}>{running ? "Starting…" : "Run skill"}</button>
              <div className="muted small">Uses the model selected in the composer.</div>
            </form>
          )}
        </div>
      )}
    </div>
  );
}

export default function Composer({ placeholder, busy, models, model, defaultModel, onModelChange,
                                   ensureSession, onSend, skills, onRunSkill, restore, suggestion, onOpenModels,
                                   draft, onDraft, onStop, stopping }: {
  placeholder: string;
  busy: boolean;
  onStop?: () => void;   // stop the question being researched (shown in place of Send while busy)
  stopping?: boolean;    // a stop was asked for and is taking effect
  models: ModelTool[];
  model: Choice | null;            // the session's model and effort (null = the Lead Analyst's)
  defaultModel: Choice;            // the Lead role's model and effort
  onModelChange: (c: Choice | null) => void;
  ensureSession: () => Promise<number>; // uploads need a session; creates one if needed
  onSend: (text: string, attachments: AttachmentInfo[]) => void;
  skills: Json[];
  onRunSkill: (skill: Json, params: Record<string, string>) => Promise<void>;
  restore?: { text: string; nonce: number }; // put text back in the box (e.g. after Cancel)
  suggestion?: string;  // shown as grey text in the empty box; Tab fills it in, typing replaces it
  onOpenModels?: () => void;  // refresh the model list (e.g. a local model server was just started)
  draft?: Draft;                  // what was in the box when you last left this session
  onDraft?: (d: Draft) => void;   // called as the box changes, so the draft can be kept
}) {
  const [text, setText] = useState(draft?.text ?? "");
  useEffect(() => { if (restore) { setText(restore.text); box.current?.focus(); } }, [restore?.nonce]);
  const [files, setFiles] = useState<Pending[]>(draft?.files ?? []);
  useEffect(() => {  // keep the draft (uploads still in progress aren't kept)
    onDraft?.({ text, files: files.filter((f): f is Draft["files"][number] => !!f.info) });
  }, [text, files]);  // eslint-disable-line react-hooks/exhaustive-deps
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const modelPop = usePopover();

  const ghost = !text && suggestion && !busy ? suggestion : "";  // the suggestion shows only while the box is empty
  const current = model ?? defaultModel;
  const options = choiceOptions(models, { allowAuto: true, current });
  const usable = options.filter((o) => o.available || sameChoice(models, o, current));
  const effective = models.find((m) => m.id === current.id);
  const effectiveOption = options.find((o) => sameChoice(models, o, current));
  const uploading = files.some((f) => !f.info && !f.error);
  const ready = files.filter((f) => f.info);
  const canSend = !busy && !uploading && (text.trim().length > 0 || ready.length > 0);

  // Grow the text box with its content, up to a limit.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 240)}px`;
  }, [text]);

  async function addFiles(list: FileList | File[]) {
    const arr = Array.from(list);
    if (!arr.length) return;
    const entries = arr.map((f) => ({ key: `${Date.now()}-${Math.random()}`, name: f.name }));
    setFiles((cur) => [...cur, ...entries]);
    let sid: number;
    try { sid = await ensureSession(); } catch (e: any) {
      setFiles((cur) => cur.map((p) => entries.some((x) => x.key === p.key) ? { ...p, error: e.message } : p));
      return;
    }
    await Promise.all(arr.map(async (f, i) => {
      const key = entries[i].key;
      try {
        const info = await uploadAttachment(sid, f);
        setFiles((cur) => cur.map((p) => (p.key === key ? { ...p, info } : p)));
      } catch (e: any) {
        setFiles((cur) => cur.map((p) => (p.key === key ? { ...p, error: e.message } : p)));
      }
    }));
  }

  function removeFile(p: Pending) {
    setFiles((cur) => cur.filter((x) => x.key !== p.key));
    // Unsent uploads are cleaned up on the server too (best effort).
    if (p.info) ensureSession().then((sid) => fetch(`/api/sessions/${sid}/attachments/${p.info!.id}`, { method: "DELETE" })).catch(() => {});
  }

  function submit() {
    if (!canSend) return;
    onSend(text, ready.map((f) => f.info!));
    setText("");
    setFiles([]);
  }

  return (
    <div className={`composer-card ${dragging ? "dragging" : ""}`}
         onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
         onDragLeave={() => setDragging(false)}
         onDrop={(e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files); }}>
      {files.length > 0 && (
        <div className="chips">
          {files.map((f) => (
            <span key={f.key} className={`chip ${f.error ? "chip-error" : ""}`} title={f.error ?? f.name}>
              {f.info || f.error ? <FileIcon /> : <span className="spinner small" />}
              <span className="chip-name">{f.name}</span>
              {f.error && <span className="chip-err">{f.error}</span>}
              <button type="button" className="chip-x" aria-label={`Remove ${f.name}`} onClick={() => removeFile(f)}><Close /></button>
            </span>
          ))}
        </div>
      )}
      <div className="ghost-wrap" onClick={() => box.current?.focus()}>
        <textarea ref={box} rows={1} value={text} placeholder={ghost ? "" : placeholder}
                  aria-label={ghost ? `Message. Suggested: ${ghost}. Press Tab to use it.` : placeholder}
                  onChange={(e) => setText(e.target.value)}
                  onPaste={(e) => { if (e.clipboardData.files.length) { e.preventDefault(); addFiles(e.clipboardData.files); } }}
                  onKeyDown={(e) => {
                    if (e.key === "Tab" && !e.shiftKey && ghost) { e.preventDefault(); setText(ghost); return; }
                    if (e.key === "Escape" && busy && onStop && !stopping) { e.preventDefault(); onStop(); return; }
                    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); }
                  }} />
        {ghost && (
          <div className="ghost" aria-hidden="true">{ghost} <kbd>Tab</kbd></div>
        )}
      </div>
      <div className="composer-bar">
        <div className="pop-anchor" ref={modelPop.ref}>
          <button type="button" className="tool-btn model-btn" onClick={() => { if (!modelPop.open) onOpenModels?.(); modelPop.setOpen(!modelPop.open); }}
                  title="Model the Lead Analyst uses for this session">
            <ModelMark color={VENDOR_COLORS[effective?.provider ?? ""]} />
            <strong className="model-name">{effectiveOption?.short ?? "Model"}</strong>
            {effective && !effective.available && <span className="error small">no API key</span>}
            <Chevron />
          </button>
          {modelPop.open && (
            <div className="popover up">
              <div className="pop-title">Lead Analyst model and effort <span className="muted">· this session</span></div>
              {usable.length === 0 && <div className="pop-item muted">No models available. Add an API key to .env, or start a local model server and add its models in Tools → Models.</div>}
              {groupOptions(usable).map(([group, list]) => (
                <div key={group}>
                  <div className="pop-group">{group}</div>
                  {list.map((o) => {
                    const m = o.model;
                    const selected = sameChoice(models, o, current);
                    const isDefault = sameChoice(models, o, defaultModel);
                    return (
                      <button key={o.key} className="pop-item row" onClick={() => {
                        onModelChange(isDefault ? null : normalize(models, o));
                        modelPop.setOpen(false);
                      }}>
                        <span className="inline-start">
                          <ModelMark color={VENDOR_COLORS[m.provider]} />
                          <span>
                            <strong>{o.short}</strong>
                            {isDefault && <span className="badge">default</span>}
                            {m.local && m.loaded === true && <span className="badge badge-ok">loaded</span>}
                            {m.local && m.loaded === false && <span className="badge badge-warn" title="Load it in its app first (or turn on just-in-time loading)">not loaded</span>}
                            {o.effort === "auto" && <span className="muted block">Low, Medium or High for each question</span>}
                            {o.note && <span className="muted block">{o.note}</span>}
                          </span>
                        </span>
                        {selected && <Check />}
                      </button>
                    );
                  })}
                </div>
              ))}
              <div className="muted small pop-foot">Listed: vendors with an API key in .env, and local models you added (while their server runs). Specialists keep the models set in Team.</div>
            </div>
          )}
        </div>
        <button type="button" className="tool-btn" onClick={() => fileInput.current?.click()}><Paperclip /> <span className="tool-label">Attach</span></button>
        <input ref={fileInput} type="file" multiple accept={ACCEPT} hidden
               onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = ""; }} />
        <SkillsMenu skills={skills} onRun={onRunSkill} />
        <span className="spacer" />
        {busy && onStop ? (
          <button type="button" className="send-btn stop-btn" disabled={stopping} onClick={onStop}
                  aria-label="Stop" title={stopping ? "Stopping…" : "Stop researching (Esc)"}><StopSquare /></button>
        ) : (
          <button type="button" className="send-btn" disabled={!canSend} onClick={submit}
                  aria-label="Send" title={uploading ? "Waiting for uploads…" : "Send (Enter)"}><ArrowUp /></button>
        )}
      </div>
    </div>
  );
}
