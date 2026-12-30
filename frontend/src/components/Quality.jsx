import React, { useMemo, useState } from "react";
import { api } from "../api.js";
import { ErrorBox, Loading, Tabs, useAsync } from "./common.jsx";

const SEV = { error: ["red", "Error"], warning: ["amber", "Warning"], info: ["grey", "Note"] };
const CAT = {
  duplicate_id: "Duplicate IDs", duplicate_record: "Duplicate records", duplicate_value: "Repeated values", duplicate_edge: "Duplicate relationships",
  duplicate_assignment: "Duplicate assignments", missing_reference: "Missing references", missing_relationship: "Missing relationships",
  missing_field: "Missing fields", invalid_value: "Invalid values", invalid_connection: "Invalid connections", inconsistent_connection: "Inconsistent connections",
  inconsistent_resource: "Inconsistent resource data", possible_duplicate_person: "Possible duplicate people", similar_names: "Similar names",
  unrecorded_attribute: "Not recorded", unmodelled_device: "Unmodelled rack devices", missing_file: "Missing files",
};

export default function Quality({ onOpenEntity }) {
  const { loading, data, error } = useAsync(() => api.quality(), []);
  const [tab, setTab] = useState("issues");
  const [sev, setSev] = useState("all");
  const [cat, setCat] = useState("all");
  const [text, setText] = useState("");
  const rows = useMemo(() => (data ? data.issues.filter((i) =>
    (sev === "all" || i.severity === sev) && (cat === "all" || i.category === cat) &&
    (!text || (i.message + (i.entity_display || "")).toLowerCase().includes(text.toLowerCase()))) : []), [data, sev, cat, text]);
  if (loading) return <Loading what="validation report" />;
  if (error) return <ErrorBox error={error} />;
  const ps = data.parse_status;
  return (
    <div className="stack">
      <div className="page-head"><div><h1>Data quality</h1>
        <div className="muted">Read-only checks of the source data. Nothing is corrected, merged or inferred; each finding names the records involved.</div></div></div>
      <div className="grid cols-4">
        <div className="card metric"><div className="l">Findings</div><div className="v">{data.total}</div></div>
        {Object.entries(SEV).map(([k, [cls, label]]) => <div className="card metric" key={k}><div className="l">{label}s</div><div className="v">{data.by_severity[k] || 0}</div></div>)}
        <div className="card metric"><div className="l">Unusable relationships</div><div className="v">{ps.bad_edges + ps.duplicate_edges}</div>
          <div className="small muted">{ps.bad_edges} dangling, {ps.duplicate_edges} repeated (counted once)</div></div>
      </div>
      <div className="card">
        <Tabs value={tab} onChange={setTab} items={[["issues", `Findings (${data.total})`], ["coverage", "Field coverage"]]} />
        {tab === "issues" && (
          <div className="stack">
            <div className="row">
              <select aria-label="Severity" value={sev} onChange={(e) => setSev(e.target.value)}><option value="all">All severities</option>{Object.entries(SEV).map(([k, [, l]]) => <option key={k} value={k}>{l}</option>)}</select>
              <select aria-label="Category" value={cat} onChange={(e) => setCat(e.target.value)}><option value="all">All categories</option>{Object.entries(data.by_category).map(([k, n]) => <option key={k} value={k}>{CAT[k] || k} ({n})</option>)}</select>
              <input type="search" placeholder="Filter findings" aria-label="Filter findings" value={text} onChange={(e) => setText(e.target.value)} />
              <span className="small muted">{rows.length} shown</span>
            </div>
            {rows.length === 0 ? <div className="empty">No findings match these filters.</div> : (
              <div className="table-wrap"><table className="t"><thead><tr><th>Severity</th><th>Category</th><th>Record</th><th>Finding</th></tr></thead>
                <tbody>{rows.map((i) => (
                  <tr key={i.id}><td><span className={`badge ${SEV[i.severity][0]}`}>{SEV[i.severity][1]}</span></td><td>{CAT[i.category] || i.category}</td>
                    <td>{i.entity_id ? <button className="link" onClick={() => onOpenEntity(i.entity_id)}>{i.entity_display}</button> : <span className="faint">—</span>}</td>
                    <td>{i.message}</td></tr>))}</tbody></table></div>)}
          </div>
        )}
        {tab === "coverage" && (
          <div className="table-wrap"><table className="t"><thead><tr><th>Entity</th><th>Field</th><th>Type</th><th className="num">Recorded</th><th className="num">Missing</th><th style={{ width: 160 }}>Coverage</th><th className="num">Not numeric</th></tr></thead>
            <tbody>{data.coverage.map((c) => (
              <tr key={`${c.entity}.${c.field}`}><td>{c.entity}</td><td>{c.label}{c.sensitive && <span className="badge grey" style={{ marginLeft: 6 }}>Contact</span>}</td><td>{c.type}</td>
                <td className="num">{c.filled}</td><td className="num">{c.missing}</td>
                <td><div className="bar"><i style={{ width: `${c.total ? (100 * c.filled) / c.total : 0}%` }} /></div></td>
                <td className="num">{c.invalid_numeric || "—"}</td></tr>))}</tbody></table></div>
        )}
      </div>
    </div>
  );
}
