/** One specialist's report (or a Lead turn) on its own page, opened from the trace: read, copy,
 *  download as Markdown or print. /research/:id/report/:runId */
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Json, api } from "../api";
import { Markdown } from "../DataTable";
import { useSettings } from "../settings";

export default function RunReport() {
  const { id, runId } = useParams();
  const { fmt } = useSettings();
  const [run, setRun] = useState<Json | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    api.get(`/sessions/${id}/runs/${runId}`).then(setRun).catch((e) => setError(e.message));
  }, [id, runId]);

  if (error) return <div className="page"><p className="error">Couldn't load this report: {error}</p></div>;
  if (!run) return <div className="page"><p className="muted">Loading…</p></div>;

  const when = run.finished_at ?? run.started_at;
  const copy = async () => {
    await navigator.clipboard.writeText(run.output ?? "");
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <div className="page report-page">
      <div className="inline report-actions" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
        <Link to={`/research/${id}`}>← {run.session_title || "Back to the session"}</Link>
        <span className="inline">
          <button onClick={copy} disabled={!run.output}>{copied ? "Copied" : "Copy"}</button>
          <a className="button" href={`/api/sessions/${id}/runs/${runId}/report.md`} download>Download .md</a>
          <button onClick={() => window.print()}>Print</button>
        </span>
      </div>
      <h1 style={{ marginBottom: 4 }}>{run.role_name} report</h1>
      <p className="muted small" style={{ marginTop: 0 }}>
        {when ? fmt(when) : ""}{run.model ? ` · ${run.model}` : ""}{run.effort ? ` (${run.effort})` : ""}
        {run.status === "running" ? " · still working" : ""}
      </p>
      <h3>Question</h3>
      <div className="trace-text" style={{ whiteSpace: "pre-wrap" }}>{run.input}</div>
      <h3>Report</h3>
      {run.error && <p className="error">{run.error}</p>}
      {run.output ? <Markdown text={run.output} /> : <p className="muted">No report{run.status === "running" ? " yet" : ""}.</p>}
    </div>
  );
}
