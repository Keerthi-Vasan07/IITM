import React, { useState } from "react";
import { api } from "../api.js";
import { BarChart, ErrorBox, Loading, StatusBadge, fmt, useAsync } from "./common.jsx";

function AnalyticCard({ a, onQuery }) {
  const [key, setKey] = useState(a.chart.values[0]);
  const [table, setTable] = useState(false);
  const cols = a.columns;
  const col = cols.find((c) => c.key === key) || cols.find((c) => c.key === a.chart.values[0]);
  const labelKey = a.chart.label;
  const data = a.rows.slice(0, 20).map((r) => ({ label: r[labelKey] ?? "(not recorded)", value: r[key], muted: r[labelKey] == null }));
  const calc = a.calculations.find((c) => c.name === key);
  return (
    <div className="card stack">
      <div className="row between"><h2 style={{ margin: 0 }}>{a.title}</h2>
        {a.chart.values.length > 1 && <select aria-label="Measure" value={key} onChange={(e) => setKey(e.target.value)}>
          {a.chart.values.map((v) => <option key={v} value={v}>{(cols.find((c) => c.key === v) || {}).label || v}</option>)}</select>}</div>
      <div className="small muted">{a.description}</div>
      <BarChart data={data} unit={col && col.unit} />
      {calc && calc.status !== "complete" && <div className="notice">{calc.status === "unsupported" ? "No recorded values." : `${calc.n_excluded} of ${calc.n_scope} record(s) have no usable value and are excluded from this total.`}</div>}
      {a.warnings.map((w, i) => <div key={i} className="small muted">{w.message}</div>)}
      <div className="row">
        <button className="btn sm" onClick={() => setTable(!table)}>{table ? "Hide" : "Show"} data</button>
        <button className="btn sm" onClick={() => onQuery({ ...a.spec, title: a.title }, true)}>Open in query builder</button>
      </div>
      {table && (
        <div className="table-wrap" style={{ maxHeight: 280 }}><table className="t">
          <thead><tr>{cols.map((c) => <th key={c.key} className={c.type === "number" ? "num" : ""}>{c.label}</th>)}</tr></thead>
          <tbody>{a.rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c.key} className={c.type === "number" ? "num" : ""}>{fmt(r[c.key])}</td>)}</tr>)}</tbody></table></div>
      )}
    </div>
  );
}

export default function Analytics({ onQuery }) {
  const { loading, data, error } = useAsync(() => api.analytics(), []);
  if (loading) return <Loading what="analytics" />;
  if (error) return <ErrorBox error={error} />;
  return (
    <div className="stack">
      <div className="page-head"><div><h1>Analytics</h1>
        <div className="muted">Comparisons and distributions, each produced by a saved query specification you can open and change.</div></div></div>
      <div className="grid cols-2">{data.map((a) => <AnalyticCard key={a.id} a={a} onQuery={onQuery} />)}</div>
    </div>
  );
}
