import React, { useState } from "react";
import { getEditToken, setEditToken } from "../api.js";

export default function Settings({ health, onApply }) {
  const [edit, setEdit] = useState(getEditToken());
  const ed = (health && health.editing) || {};
  const apply = () => { setEditToken(edit.trim()); onApply(); };
  return (
    <div className="stack">
      <div className="page-head"><div><h1>Settings</h1><div className="muted">Editing of the workbook.</div></div></div>
      <div className="grid">
        <div className="card stack">
          <h2>Editing</h2>
          <div className="small">Status: <span className={`badge ${ed.authorised ? "blue" : "grey"}`}>{ed.authorised ? "Enabled" : ed.read_only ? "Server is read-only" : !ed.workbook ? "Workbook not found" : "Needs edit token"}</span></div>
          <div className="small muted">{ed.requires_token ? "This server requires an edit token." : "No edit token is configured on this server (set IITM_EDIT_TOKEN to require one)."}</div>
          <label className="field">Edit token<input type="password" value={edit} onChange={(e) => setEdit(e.target.value)} autoComplete="off" /></label>
        </div>
      </div>
      <div><button className="btn primary" onClick={apply}>Apply</button></div>
      <div className="small faint">Tokens are kept in this browser tab only (session storage).</div>
    </div>
  );
}
