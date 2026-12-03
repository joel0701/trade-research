/** Header items next to Support: the app's memory use, and a quick link to Tools → Trash with
 * the number of sessions in it. Refreshed every 10 seconds, and when you change pages. */
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "./api";
import { MemoryIcon, TrashIcon } from "./icons";
import { bytes } from "./pages/Trash";

type Status = { memory: { total: number; parts: { label: string; bytes: number }[]; system_total: number };
                trash: { sessions: number } };

/** Ask the header to refresh now (e.g. after moving a session to Trash). */
export const refreshHeaderStatus = () => window.dispatchEvent(new Event("header-status"));

export default function HeaderStatus() {
  const [s, setS] = useState<Status | null>(null);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    const load = () => api.get<Status>("/system/status").then(setS).catch(() => {});
    load();
    const t = setInterval(load, 10_000);
    window.addEventListener("header-status", load);
    return () => { clearInterval(t); window.removeEventListener("header-status", load); };
  }, [location.pathname]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  // This browser tab's JavaScript memory (Chrome and Edge report it; Safari and Firefox don't).
  const heap: number | undefined = (performance as any).memory?.usedJSHeapSize;
  const n = s?.trash.sessions ?? 0;
  const lines = s ? [...s.memory.parts.map((p) => `${p.label}: ${bytes(p.bytes)}`),
                     ...(heap ? [`This browser tab (JavaScript): ${bytes(heap)}`] : [])] : [];

  return (
    <>
      {s && (
        <span className="header-mem" ref={box}>
          <button className="header-chip" onClick={() => setOpen(!open)} aria-expanded={open}
                  title={`Memory (RAM) the app is using\n${lines.join("\n")}`}>
            <MemoryIcon /><span>{bytes(s.memory.total)}</span>
          </button>
          {open && (
            <div className="header-mem-pop" role="dialog" aria-label="Memory use">
              <strong>Memory in use</strong>
              <table>
                <tbody>
                  {s.memory.parts.map((p) => <tr key={p.label}><td>{p.label}</td><td>{bytes(p.bytes)}</td></tr>)}
                  <tr className="total"><td>App total</td><td>{bytes(s.memory.total)}</td></tr>
                  {heap ? <tr><td>This browser tab (JavaScript)</td><td>{bytes(heap)}</td></tr> : null}
                </tbody>
              </table>
              <p className="muted small">RAM in use right now (resident memory), of {bytes(s.memory.system_total)} on this
                computer. Local model apps (e.g. Ollama) and the browser itself aren't included.</p>
            </div>
          )}
        </span>
      )}
      <button className={`header-chip trash-link${location.pathname === "/tools" && location.search.includes("trash") ? " active" : ""}`}
              onClick={() => navigate("/tools?tab=trash")}
              title={n ? `Trash: ${n} deleted ${n === 1 ? "session" : "sessions"}` : "Trash is empty"} aria-label="Open Trash">
        <TrashIcon />{n > 0 && <span className="trash-count">{n > 99 ? "99+" : n}</span>}
      </button>
    </>
  );
}
