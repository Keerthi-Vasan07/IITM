import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { openRecord } from "../nav.js";
import { ErrorBox, Loading, useAsync } from "./common.jsx";
import ResultView from "./ResultView.jsx";

function EntityPicker({ param, value, onChange }) {
  const { data, loading } = useAsync(() => api.entities(param.entity), [param.entity]);
  const [filter, setFilter] = useState("");
  if (loading) return <span className="small muted">Loading…</span>;
  const all = data || [];
  const shown = all.filter((e) => !filter || (e.display + " " + e.subtitle + " " + e.id).toLowerCase().includes(filter.toLowerCase()));
  return (
    <label className="field">{param.label}
      {all.length > 12 && <input type="search" placeholder={`Filter ${param.label.toLowerCase()}s…`} value={filter} onChange={(e) => setFilter(e.target.value)} aria-label={`Filter ${param.label}`} />}
      <select value={value || ""} onChange={(e) => onChange(e.target.value)} aria-label={param.label}>
        <option value="">Choose…</option>
        {shown.map((e) => <option key={e.id} value={e.id}>{e.display}{e.subtitle ? ` — ${e.subtitle}` : ""}</option>)}
      </select>
      {all.some((e) => e.duplicate_name) && param.entity === "PERSON" && <span className="small faint">Records with the same name are listed separately and are never merged.</span>}
    </label>
  );
}

function ParamInput({ param, value, onChange }) {
  if (param.kind === "entity") return <EntityPicker param={param} value={value} onChange={onChange} />;
  if (param.kind === "choice") return (
    <label className="field">{param.label}
      <select value={value || ""} onChange={(e) => onChange(e.target.value)} aria-label={param.label}>
        <option value="">Choose…</option>{param.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select></label>);
  return (
    <label className="field">{param.label}
      <input type="number" min={param.min} max={param.max} value={value ?? param.default ?? ""} onChange={(e) => onChange(e.target.value)} aria-label={param.label} /></label>);
}

function Runner({ title, params, values, setValues, onRun, running, note }) {
  const missing = params.some((p) => p.kind !== "number" && !values[p.name]);
  return (
    <div className="stack">
      {params.length > 0 && <div className="grid cols-params">{params.map((p) => <ParamInput key={p.name} param={p} value={values[p.name]} onChange={(v) => setValues({ ...values, [p.name]: v })} />)}</div>}
      <div className="row">
        <button className="btn primary" disabled={missing || running} onClick={onRun}>{running ? "Running…" : "Run"}</button>
        {missing && <span className="small muted">Choose a value for each item above.</span>}
        {note}
      </div>
    </div>
  );
}

export default function Guided({ onQuery, onOpenEntity }) {
  const cat = useAsync(() => api.guidedCatalog(), []);
  const [tab, setTab] = useState("ready");
  const [entity, setEntity] = useState(null);
  const [op, setOp] = useState(null);
  const [ready, setReady] = useState(null);
  const [values, setValues] = useState({});
  const [state, setState] = useState({ running: false, result: null, error: null });

  useEffect(() => { setValues({}); setState({ running: false, result: null, error: null }); }, [entity, op, ready, tab]);
  const run = async (kind, id, params) => {
    setState({ running: true, result: null, error: null });
    try { setState({ running: false, result: await api.guidedRun(kind, id, params), error: null }); }
    catch (e) { setState({ running: false, result: null, error: e }); }
  };
  const byCat = useMemo(() => {
    const m = {};
    ((cat.data && cat.data.ready_made) || []).forEach((r) => { (m[r.category] = m[r.category] || []).push(r); });
    return m;
  }, [cat.data]);
  if (cat.loading) return <Loading what="questions" />;
  if (cat.error) return <ErrorBox error={cat.error} />;
  const ent = cat.data.entities.find((e) => e.type === entity);
  const operation = ent && ent.operations.find((o) => o.id === op);
  const rm = cat.data.ready_made.find((r) => r.id === ready);
  const result = state.result;

  return (
    <div className="stack">
      <div className="page-head"><div><h1>Ask a question</h1>
        <div className="muted">Pick a ready-made question, or choose what you are interested in and what you want to know. Every answer shows exactly which records were used.</div></div></div>
      <div className="card">
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === "ready"} onClick={() => setTab("ready")}>Ready-made questions</button>
          <button role="tab" aria-selected={tab === "guided"} onClick={() => setTab("guided")}>Guided builder</button>
        </div>

        {tab === "ready" && (
          <div className="stack">
            {Object.entries(byCat).map(([c, items]) => (
              <div key={c}><div className="small muted" style={{ marginBottom: 6 }}>{c}</div>
                <div className="chips">{items.map((r) => <button key={r.id} className={"chip" + (ready === r.id ? " on" : "")} aria-pressed={ready === r.id} onClick={() => setReady(r.id)}>{r.title}</button>)}</div></div>
            ))}
            {rm && <div className="card flat"><h3>{rm.title}</h3>
              <Runner params={rm.params} values={values} setValues={setValues} running={state.running} onRun={() => run("READY", rm.id, values)} /></div>}
          </div>
        )}

        {tab === "guided" && (
          <div className="stack">
            <div><div className="step-h"><span>1</span> What are you interested in?</div>
              <div className="chips">{cat.data.entities.map((e) => <button key={e.type} className={"chip" + (entity === e.type ? " on" : "")} aria-pressed={entity === e.type} onClick={() => { setEntity(e.type); setOp(null); }}>{e.label}</button>)}</div></div>
            {ent && <div><div className="step-h"><span>2</span> What do you want to do?</div>
              <div className="ops">{ent.operations.map((o) => (
                <button key={o.id} className={"op" + (op === o.id ? " on" : "")} aria-pressed={op === o.id} onClick={() => setOp(o.id)}><b>{o.label}</b><small>{o.description}</small></button>))}</div></div>}
            {operation && <div><div className="step-h"><span>3</span> {operation.params.length ? "Choose and run" : "Run"}</div>
              <Runner params={operation.params} values={values} setValues={setValues} running={state.running} onRun={() => run(entity, operation.id, values)} /></div>}
          </div>
        )}
      </div>

      {(state.running || state.error || result) && (
        <div className="stack">
          {result && result.guided && (
            <div className="row between"><div><b>{result.guided.summary}</b></div>
              <button className="btn sm" onClick={() => onQuery(result.spec, true)}>Refine in Advanced query</button></div>)}
          <ResultView result={result} error={state.error} loading={state.running} onOpenEntity={onOpenEntity || openRecord} />
        </div>
      )}
    </div>
  );
}
