import React, { Suspense, lazy, useEffect, useState } from "react";
import { api } from "../api.js";
import { onServerEvent } from "../events.js";
import { ErrorBox, Loading, useAsync } from "./common.jsx";

const WorkbookEditor = lazy(() => import("./WorkbookEditor.jsx"));

function Activity() {
  const [tick, setTick] = useState(0);
  const { loading, data, error } = useAsync(() => api.audit({ limit: 100 }), [tick]);
  useEffect(() => onServerEvent(() => setTick((t) => t + 1)), []);
  if (loading && !data) return <Loading what="activity" />;
  if (error) return <ErrorBox error={error} />;
  return (
    <div className="card stack">
      <div className="row" style={{ alignItems: "center", gap: 8 }}>
        <h2 style={{ margin: 0 }}>Recorded activity</h2><span style={{ flex: 1 }} />
        <a className="btn sm" href="/api/reports/activity?format=xlsx" download>Download Excel</a>
        <a className="btn sm" href="/api/reports/activity?format=pdf" download>Download PDF</a>
      </div>
      <div className="small muted">Only events the application actually recorded are listed. Nothing is reconstructed from the current workbook.</div>
      {data.length === 0 ? <div className="empty">No activity has been recorded yet.</div> : (
        <div className="table-wrap" style={{ maxHeight: 420 }}><table className="t"><thead><tr><th>Time</th><th>Source</th><th>Action</th><th>Summary</th></tr></thead>
          <tbody>{data.map((e) => <tr key={e.id}><td>{e.ts}</td><td>{e.source}</td><td><code>{e.action}</code></td><td>{e.summary}</td></tr>)}</tbody></table></div>)}
    </div>
  );
}

function Archives({ can }) {
  const [tick, setTick] = useState(0);
  const { data } = useAsync(() => api.archives(), [tick]);
  const [msg, setMsg] = useState(null);
  if (!data || !data.length) return null;
  return (
    <div className="card">
      <h2>Archived RAC worksheets</h2>
      <div className="small muted" style={{ marginBottom: 8 }}>Deleted worksheets are archived, never destroyed. Restoring brings back the sheet, its RAC identity and its 3D position.</div>
      {msg && <div className="notice info">{msg}</div>}
      <table className="t"><thead><tr><th>Worksheet</th><th>Archived</th><th /></tr></thead><tbody>
        {data.map((a) => <tr key={a.id}><td>{a.sheet}</td><td>{a.archived}</td><td style={{ textAlign: "right" }}>
          <button className="btn sm" disabled={!can} onClick={async () => { try { await api.restoreArchive(a.id); setMsg(`Restored ${a.sheet}.`); setTick((t) => t + 1); } catch (e) { setMsg(e.message); } }}>Restore</button></td></tr>)}
      </tbody></table>
    </div>
  );
}

function DataPanel() {
  const [tick, setTick] = useState(0);
  const { loading, data, error } = useAsync(() => api.dataInfo(), [tick]);
  useEffect(() => onServerEvent((ev) => { if (ev.kind === "data_changed") setTick((t) => t + 1); }), []);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const act = async (fn, ok) => {
    setBusy(true); setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: ok(r) }); setTick((t) => t + 1); } catch (e) { setMsg({ ok: false, text: e.message }); } finally { setBusy(false); }
  };
  if (loading && !data) return <Loading what="data information" />;
  if (error) return <ErrorBox error={error} />;
  const can = data.editing.authorised;
  return (
    <div className="stack">
      <div className="page-head"><div><h1>Excel and data management</h1>
        <div className="muted">The Excel workbook is the editable source of truth; the JSON files used by every screen are generated from it.</div></div></div>
      {msg && <div className={`notice ${msg.ok ? "info" : ""}`} role="status">{msg.text}</div>}
      <div className="grid cols-2">
        <div className="card stack">
          <h2>Workbook</h2>
          <div className="small">File <b>{data.workbook}</b> · {data.exists ? `${Math.round(data.size_bytes / 1024)} KB · modified ${data.modified}` : "not found"}</div>
          <div className="small">Data version <code>{data.data_version}</code> · validation <span className={`badge ${data.validation.status === "valid" ? "blue" : "amber"}`}>{data.validation.status || "unknown"}</span>
            {" "}· {data.validation.warnings ?? 0} warning(s)</div>
          <div className="small muted">Edits made in the 3D panel or Inventory are written into this workbook (after an automatic backup) and the JSON is regenerated, so nothing is lost when you regenerate manually.</div>
          <div className="row">
            <a className="btn" href="/api/data/workbook" download>Download workbook</a>
            <button className="btn primary" disabled={busy || !can} onClick={() => act(() => api.regenerate(), (r) => `Regenerated from the workbook. Data version ${r.data_version}.`)}>Regenerate data from workbook</button>
          </div>
          {!can && <div className="small faint">Regenerating and restoring need editing to be enabled (Settings → edit token).</div>}
          <div className="small muted">Edited the workbook in Excel? Replace <code>dataset_v1.xlsx</code> on the server, then select “Regenerate”. Existing IDs are kept (see <code>data/id_registry.json</code>).</div>
        </div>
        <div className="card stack">
          <h2>Record counts</h2>
          <div className="grid" style={{ gridTemplateColumns: "repeat(3, 1fr)" }}>
            {Object.entries(data.counts).map(([k, v]) => <div key={k}><div className="small muted">{k}</div><b>{v}</b></div>)}
          </div>
        </div>
      </div>
      <div className="card">
        <h2>Automatic backups</h2>
        <div className="small muted" style={{ marginBottom: 8 }}>A backup of the workbook and JSON is taken before every change (latest 50 kept in <code>storage/backups</code>).</div>
        {data.backups.length === 0 ? <div className="empty">No backups yet. One is created at the first edit.</div> : (
          <div className="table-wrap" style={{ maxHeight: 260 }}><table className="t"><thead><tr><th>Backup</th><th /></tr></thead>
            <tbody>{data.backups.slice(0, 15).map((b) => (
              <tr key={b.id}><td><code>{b.id}</code></td><td style={{ textAlign: "right" }}>
                <button className="btn sm danger" disabled={busy || !can} onClick={() => window.confirm(`Restore backup ${b.id}? The current state is backed up first.`) && act(() => api.restore(b.id), () => `Restored ${b.id}.`)}>Restore</button></td></tr>))}</tbody></table></div>)}
      </div>
    </div>
  );
}

export default function DataManagement() {
  const [tab, setTab] = useState("editor");
  const { data } = useAsync(() => api.dataInfo(), []);
  const can = !!(data && data.editing && data.editing.authorised);
  return (
    <div className="stack">
      <div className="row" role="tablist" style={{ gap: 4 }}>
        {[["editor", "Workbook editor"], ["data", "Workbook, backups and archives"], ["activity", "Activity"]].map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={"btn" + (tab === k ? " primary" : "")} onClick={() => setTab(k)}>{l}</button>))}
      </div>
      {tab === "editor" && <Suspense fallback={<Loading what="spreadsheet engine" />}><WorkbookEditor canEdit={can} /></Suspense>}
      {tab === "data" && <><DataPanel /><Archives can={can} /></>}
      {tab === "activity" && <Activity />}
    </div>
  );
}
