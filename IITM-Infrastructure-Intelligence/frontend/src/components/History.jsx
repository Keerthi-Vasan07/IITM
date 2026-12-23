import React, { useState } from "react";
import { api } from "../api.js";
import { ErrorBox, Loading, Tabs, useAsync } from "./common.jsx";

const when = (s) => (s ? new Date(s).toLocaleString() : "never");
const summary = (spec) => {
  const bits = [spec.from.entity];
  if (spec.where) bits.push("filtered");
  if ((spec.expand || []).length) bits.push(`${spec.expand.length} step${spec.expand.length > 1 ? "s" : ""}`);
  if ((spec.measures || []).length) bits.push(`${spec.measures.length} calculation${spec.measures.length > 1 ? "s" : ""}`);
  if (spec.group_by) bits.push("grouped");
  return bits.join(", ");
};

export default function History({ onQuery }) {
  const [tab, setTab] = useState("saved");
  const [tick, setTick] = useState(0);
  const saved = useAsync(() => api.saved(), [tick]);
  const hist = useAsync(() => api.history(), [tick]);
  const [msg, setMsg] = useState(null);
  const refresh = () => setTick((t) => t + 1);
  const saveFromHistory = async (h) => {
    const name = window.prompt("Name for this saved query", h.title);
    if (!name) return;
    try { await api.save(name, h.spec, ""); setMsg("Saved."); refresh(); } catch (e) { setMsg(e.message); }
  };
  return (
    <div className="stack">
      <div className="page-head"><div><h1>Saved queries and history</h1>
        <div className="muted">Every query is stored as its JSON specification, so it can be run again or edited later.</div></div></div>
      {msg && <div className="notice info">{msg}</div>}
      <div className="card">
        <Tabs value={tab} onChange={setTab} items={[["saved", "Saved queries"], ["history", "History"]]} />
        {tab === "saved" && (saved.loading ? <Loading /> : saved.error ? <ErrorBox error={saved.error} /> :
          saved.data.length === 0 ? <div className="empty">No saved queries yet. Build a query, name it, and select Save as new.</div> :
          <div className="table-wrap"><table className="t"><thead><tr><th>Name</th><th>Summary</th><th>Last run</th><th className="num">Runs</th><th /></tr></thead>
            <tbody>{saved.data.map((q) => (
              <tr key={q.id}><td><b>{q.name}</b>{q.description && <div className="small muted">{q.description}</div>}</td><td className="small">{summary(q.spec)}</td>
                <td className="small">{when(q.last_run_at)}</td><td className="num">{q.run_count}</td>
                <td><span className="row" style={{ justifyContent: "flex-end" }}>
                  <button className="btn sm primary" onClick={() => onQuery(q.spec, true, { savedId: q.id, name: q.name, description: q.description })}>Run</button>
                  <button className="btn sm" onClick={() => onQuery(q.spec, false, { savedId: q.id, name: q.name, description: q.description })}>Edit</button>
                  <button className="btn sm danger" onClick={async () => { if (window.confirm(`Delete “${q.name}”?`)) { await api.deleteSaved(q.id); refresh(); } }}>Delete</button></span></td></tr>))}</tbody></table></div>)}
        {tab === "history" && (hist.loading ? <Loading /> : hist.error ? <ErrorBox error={hist.error} /> :
          <div className="stack">
            <div className="row between"><span className="muted small">{hist.data.length} recent run{hist.data.length === 1 ? "" : "s"}</span>
              {hist.data.length > 0 && <button className="btn sm danger" onClick={async () => { if (window.confirm("Clear all history?")) { await api.clearHistory(); refresh(); } }}>Clear history</button>}</div>
            {hist.data.length === 0 ? <div className="empty">Run a query and it will appear here.</div> :
              <div className="table-wrap"><table className="t"><thead><tr><th>When</th><th>Query</th><th>Outcome</th><th className="num">Rows</th><th /></tr></thead>
                <tbody>{hist.data.map((h) => (
                  <tr key={h.id}><td className="small">{when(h.ran_at)}</td><td><b>{h.title}</b><div className="small muted">{summary(h.spec)}</div></td>
                    <td><span className={`badge ${h.status === "ok" ? "blue" : "amber"}`}>{h.status === "ok" ? "Completed" : h.status === "ambiguous" ? "Needed a choice" : h.status}</span></td>
                    <td className="num">{h.rows ?? "—"}</td>
                    <td><span className="row" style={{ justifyContent: "flex-end" }}>
                      <button className="btn sm primary" onClick={() => onQuery(h.spec, true)}>Run again</button>
                      <button className="btn sm" onClick={() => onQuery(h.spec, false)}>Edit</button>
                      <button className="btn sm" onClick={() => saveFromHistory(h)}>Save</button></span></td></tr>))}</tbody></table></div>}
          </div>)}
      </div>
    </div>
  );
}
