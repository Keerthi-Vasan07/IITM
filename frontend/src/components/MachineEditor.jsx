import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { openRecord, viewIn3D } from "../nav.js";
import { ErrorBox, Loading } from "./common.jsx";

const show = (v) => (v === null || v === undefined || v === "" ? <span className="null">Not recorded</span> : String(v));

function FieldRow({ f, draft, onChange, editing, error }) {
  const val = draft !== undefined ? draft : f.display ?? f.value ?? "";
  const can = editing && f.editable;
  return (
    <label className={`ed-row ${error ? "bad" : ""}`}>
      <span className="ed-label">{f.label}{f.unit ? <em> ({f.unit})</em> : null}</span>
      {can
        ? <input type="text" value={val ?? ""} onChange={(e) => onChange(f.name, e.target.value)} aria-label={f.label} aria-invalid={!!error} />
        : <span className="ed-val">{show(f.display ?? f.value)}</span>}
      {f.note && <span className="small faint ed-note">{f.note}</span>}
      {error && <span className="ed-err" role="alert">{error}</span>}
    </label>
  );
}

function SelectRow({ label, value, options, onChange, editing, error, id }) {
  return (
    <label className={`ed-row ${error ? "bad" : ""}`}>
      <span className="ed-label">{label}</span>
      {editing
        ? <select value={value ?? ""} onChange={(e) => onChange(e.target.value)} aria-label={label}>
            <option value="">— none —</option>
            {options.map((o) => <option key={o.id} value={o.name}>{o.name}{o.rac ? ` (${o.rac})` : ""}</option>)}
          </select>
        : <span className="ed-val">{show(value)}</span>}
      {error && <span className="ed-err" role="alert">{error}</span>}
    </label>
  );
}

/** Person · Machine · Power panel with Edit / Save / Cancel.  `onSaved` lets the caller refresh 3D + search. */
export default function MachineEditor({ machineId, onSaved, onClose, compact = false, showNav = true }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState({ machine: {}, persons: {} });
  const [issues, setIssues] = useState({});
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(null);

  const load = useCallback(() => {
    setErr(null);
    return api.machineDetail(machineId).then((x) => { setD(x); return x; }, setErr);
  }, [machineId]);
  useEffect(() => { setD(null); setEditing(false); setDraft({ machine: {}, persons: {} }); setIssues({}); setMsg(null); load(); }, [machineId, load]);

  const setM = (k, v) => setDraft((p) => ({ ...p, machine: { ...p.machine, [k]: v } }));
  const setP = (pid) => (k, v) => setDraft((p) => ({ ...p, persons: { ...p.persons, [pid]: { ...(p.persons[pid] || {}), [k]: v } } }));
  const dirty = useMemo(() => Object.keys(draft.machine).length > 0 || Object.values(draft.persons).some((x) => Object.keys(x).length), [draft]);

  const cancel = () => { setEditing(false); setDraft({ machine: {}, persons: {} }); setIssues({}); setMsg(null); setConfirm(null); };

  const save = async (confirmed = false) => {
    setBusy(true); setMsg(null);
    try {
      const res = await api.saveMachine(machineId, { machine: draft.machine, persons: draft.persons, expected_version: d.data_version, confirm: confirmed });
      setD(res.detail); setEditing(false); setDraft({ machine: {}, persons: {} }); setIssues({}); setConfirm(null);
      setMsg({ ok: true, text: res.status === "unchanged" ? "No changes to save." : `Saved to the workbook and data regenerated (${res.written.length} field${res.written.length === 1 ? "" : "s"}).`, warnings: res.warnings });
      onSaved && onSaved(res);
    } catch (e) {
      const p = e.payload || {};
      if (p.code === "VALIDATION") {
        const map = {};
        (p.issues || []).forEach((i) => { map[i.field] = i.message; });
        setIssues(map); setMsg({ ok: false, text: "Some values are not valid. Fix the highlighted fields." });
      } else if (p.code === "WOULD_REMOVE_ENTITIES") setConfirm(p);
      else if (p.code === "STALE_DATA") setMsg({ ok: false, text: p.message, reload: true });
      else setMsg({ ok: false, text: e.message });
    } finally { setBusy(false); }
  };

  if (err) return <ErrorBox error={err} />;
  if (!d) return <Loading what="machine" />;
  const caps = d.capabilities;
  const pw = d.power;
  const pduOpts = d.options.pdus, sockOpts = d.options.sockets;
  const pduVal = (k) => (draft.machine[k] !== undefined ? draft.machine[k] : pw[k].value);

  return (
    <div className={`mpanel ${compact ? "compact" : ""}`}>
      <div className="mp-head">
        <div>
          <div className="small muted">Machine</div>
          <h2 style={{ margin: 0 }}>{d.display}</h2>
          <div className="small muted">{d.rac ? d.rac.display : "No RAC recorded"}{d.positions.length ? ` · ${d.positions.join(", ")}` : ""}</div>
        </div>
        <div className="row">
          {onClose && <button className="btn ghost sm" onClick={onClose} aria-label="Close panel">✕</button>}
        </div>
      </div>
      {showNav && (
        <div className="row" style={{ margin: "6px 0 10px" }}>
          <button className="btn sm" onClick={() => viewIn3D(d.id)}>View in 3D</button>
          <button className="btn sm" onClick={() => openRecord(d.id)}>Open relationships</button>
          {d.rac && <button className="btn sm" onClick={() => viewIn3D(d.rac.id)}>Show RAC</button>}
        </div>
      )}
      <div className="row between" style={{ marginBottom: 8 }}>
        {!editing
          ? <button className="btn primary sm" disabled={!caps.can_edit} title={caps.can_edit ? "" : "Editing is disabled or needs the edit token (Settings)"} onClick={() => setEditing(true)}>Edit</button>
          : <span className="row"><button className="btn primary sm" disabled={busy || !dirty} onClick={() => save(false)}>{busy ? "Saving…" : "Save"}</button>
            <button className="btn sm" disabled={busy} onClick={cancel}>Cancel</button></span>}
        {!caps.can_edit && <span className="small faint">Read-only</span>}
      </div>
      {msg && <div className={`notice ${msg.ok ? "info" : ""}`} role="status">{msg.text}
        {msg.warnings && msg.warnings.map((w, i) => <div key={i} className="small">⚠ {w}</div>)}
        {msg.reload && <button className="btn sm" style={{ marginLeft: 8 }} onClick={() => { load(); cancel(); }}>Reload record</button>}</div>}
      {confirm && (
        <div className="notice" role="alertdialog">
          <b>Confirm removal from the inventory</b>
          <div className="small">{confirm.message}</div>
          <div className="row" style={{ marginTop: 6 }}>
            <button className="btn sm danger" onClick={() => save(true)}>Save anyway</button>
            <button className="btn sm" onClick={() => setConfirm(null)}>Keep editing</button>
          </div>
        </div>
      )}

      <section className="mp-sec">
        <h3>A · Person details</h3>
        {d.owners.length === 0 && <div className="small muted">No person is recorded for this machine. Owners are assigned in the workbook.</div>}
        {d.owners.map((o) => (
          <div key={o.ref.id} className="mp-owner">
            <div className="row between"><b>{o.ref.display}</b><span className="small faint">{o.ref.id} · {o.source_sheet}</span></div>
            {o.fields.map((f) => <FieldRow key={f.name} f={f} editing={editing} draft={(draft.persons[o.ref.id] || {})[f.name]} onChange={setP(o.ref.id)} error={issues[`${o.ref.id}.${f.name}`]} />)}
            <div className="small muted">Associated with {o.machine_count} machine{o.machine_count === 1 ? "" : "s"}.</div>
            {o.possible_duplicates.length > 0 && <div className="notice small">Another record has a similar name ({o.possible_duplicates.map((x) => `${x.id} in ${x.source_sheet}`).join(", ")}). Records are never merged automatically; edits here change only <b>{o.ref.id}</b>.</div>}
          </div>
        ))}
      </section>

      <section className="mp-sec">
        <h3>B · Machine details</h3>
        {d.machine.map((f) => <FieldRow key={f.name} f={f} editing={editing} draft={draft.machine[f.name]} onChange={setM} error={issues[f.name]} />)}
        <div className="ed-row"><span className="ed-label">RAC assignment</span><span className="ed-val">{d.placement.rac ? d.placement.rac.display : <span className="null">Not recorded</span>}</span></div>
        <div className="ed-row"><span className="ed-label">Rack position</span><span className="ed-val">{d.positions.length ? d.positions.join(", ") : <span className="null">Not recorded</span>}</span></div>
        <div className="ed-row"><span className="ed-label">Machine size</span><span className="ed-val">{d.u_size != null ? `${d.u_size} U` : <span className="null">Not recorded</span>}</span></div>
        <div className="small faint">RAC and rack position come from the workbook rows; change them in the workbook (Data management). Machine size is derived from “U model”.</div>
      </section>

      <section className="mp-sec">
        <h3>C · Power details</h3>
        <div className="small muted" style={{ marginBottom: 6 }}>{pw.label_note}</div>
        {pw.fields.map((f) => <FieldRow key={f.name} f={{ ...f, label: f.name === "power_watts" ? "Recorded power rating" : f.label }} editing={editing} draft={draft.machine[f.name]} onChange={setM} error={issues[f.name]} />)}
        <SelectRow label="Connected PDU (column 1)" value={pduVal("pdu_1")} options={pduOpts} editing={editing} onChange={(v) => setM("pdu_1", v)} error={issues.pdu_1} />
        <SelectRow label="Secondary PDU (column 2)" value={pduVal("pdu_2")} options={pduOpts} editing={editing} onChange={(v) => setM("pdu_2", v)} error={issues.pdu_2} />
        <SelectRow label="Connected socket (1)" value={draft.machine.socket_1 !== undefined ? draft.machine.socket_1 : pw.socket_1.value} options={sockOpts} editing={editing} onChange={(v) => setM("socket_1", v)} error={issues.socket_1} />
        <SelectRow label="Connected socket (2)" value={draft.machine.socket_2 !== undefined ? draft.machine.socket_2 : pw.socket_2.value} options={sockOpts} editing={editing} onChange={(v) => setM("socket_2", v)} error={issues.socket_2} />
        {pw.chain.length > 0 && (
          <div className="small" style={{ marginTop: 6 }}>
            <b>Recorded chain</b>
            {pw.chain.map((c) => <div key={c.branch} className="muted">Branch {c.branch}: {[c.pdu, c.socket, c.ups, c.mcb, c.db].filter(Boolean).join(" → ") || "—"}</div>)}
          </div>
        )}
      </section>
    </div>
  );
}
