import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { ConditionRoot, StepPicker } from "./Conditions.jsx";
import ResultView from "./ResultView.jsx";
import { downloadReport } from "../api.js";
import { ErrorBox } from "./common.jsx";
import { aliasTypes, fieldsOf, prune, relOptions, uniqueAlias, useSchema } from "./schemaUtils.js";

const clone = (x) => JSON.parse(JSON.stringify(x));
const DEFAULT = { version: 1, from: { entity: "MACHINE" } };
const NUMERIC_FNS = ["sum", "avg", "min", "max"];

function Section({ title, hint, children, actions }) {
  return (
    <div className="card">
      <div className="section-title"><h2>{title}</h2>{actions}</div>
      {hint && <p className="small muted">{hint}</p>}
      {children}
    </div>
  );
}

function AliasSelect({ spec, value, onChange, label = "Records from" }) {
  const { schema } = useSchema();
  const at = aliasTypes(spec);
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {Object.entries(at).map(([a, t]) => <option key={a} value={a}>{a === "subject" ? `${schema.entities[t].label} (starting records)` : `${schema.entities[t].label} (${a})`}</option>)}
    </select>
  );
}

function FieldSelect({ etype, value, onChange, numeric, allowEntity, entityLabel = "Whole record", disallowList, label = "Field" }) {
  const { schema, contacts } = useSchema();
  let fields = fieldsOf(schema, etype, { contacts });
  if (numeric) fields = fields.filter((f) => f.type === "number");
  if (disallowList) fields = fields.filter((f) => f.type !== "list");
  return (
    <select aria-label={label} value={value || ""} onChange={(e) => onChange(e.target.value || undefined)}>
      {allowEntity ? <option value="">{entityLabel}</option> : (!value && <option value="">Choose field…</option>)}
      {fields.map((f) => <option key={f.name} value={f.name}>{f.label}{f.unit ? ` (${f.unit})` : ""}{f.computed ? " · calculated" : ""}{f.recorded === false ? " · not recorded" : ""}</option>)}
    </select>
  );
}

export default function QueryBuilder({ request, onOpenEntity }) {
  const { schema, contacts } = useSchema();
  const [spec, setSpec] = useState(clone(DEFAULT));
  const [meta, setMeta] = useState({ savedId: null, name: "", description: "" });
  const [validation, setValidation] = useState(null);
  const [result, setResult] = useState(null);
  const [reportBusy, setReportBusy] = useState(null);
  const [reportMsg, setReportMsg] = useState(null);
  const [error, setError] = useState(null);
  const [running, setRunning] = useState(false);
  const [presets, setPresets] = useState([]);
  const [labels, setLabels] = useState({});
  const [find, setFind] = useState({ text: "", matches: null, error: null });
  const [jsonText, setJsonText] = useState(null);
  const [saveMsg, setSaveMsg] = useState(null);
  const [pathHelper, setPathHelper] = useState({ target: "", paths: null });
  const offsetRef = useRef(0);

  useEffect(() => { api.presets().then(setPresets).catch(() => {}); }, []);

  const update = (fn) => setSpec((s) => { const n = clone(s); fn(n); return n; });
  const at = useMemo(() => aliasTypes(spec), [spec]);
  const entity = spec.from.entity;

  // ---- live validation (server-side; the UI never interprets the spec itself) ----
  useEffect(() => {
    const t = setTimeout(() => { api.validate(spec).then(setValidation).catch(() => setValidation(null)); }, 300);
    return () => clearTimeout(t);
  }, [spec]);

  const run = useCallback(async (s = spec, offset = 0, record = true) => {
    setRunning(true); setError(null); offsetRef.current = offset;
    try { setResult(await api.execute(s, { offset, size: 50 }, { record, saved_id: meta.savedId || undefined })); }
    catch (e) { setResult(null); setError(e); }
    finally { setRunning(false); }
  }, [spec, meta.savedId]);

  // Load a spec requested from elsewhere (presets / history / saved / explorer).
  useEffect(() => {
    if (!request) return;
    setSpec(request.spec); setMeta({ savedId: request.savedId || null, name: request.name || "", description: request.description || "" });
    setResult(null); setError(null); setSaveMsg(null); setJsonText(null);
    if (request.run) run(request.spec, 0, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request]);

  // Friendly labels for ids chosen in "from".
  useEffect(() => {
    (spec.from.ids || []).filter((id) => !labels[id]).forEach((id) =>
      api.resolve(id).then((r) => r.matches[0] && setLabels((l) => ({ ...l, [id]: r.matches[0].display }))).catch(() => {}));
  }, [spec.from.ids]);  // eslint-disable-line

  const changeEntity = (e) => setSpec({ version: 1, ...(spec.title ? { title: spec.title } : {}), from: { entity: e } });

  // ---- start entity picker ----
  const doFind = async () => {
    if (!find.text.trim()) return;
    try { const r = await api.resolve(find.text, entity); setFind({ ...find, matches: r, error: null }); }
    catch (e) { setFind({ ...find, error: e }); }
  };
  const addId = (m) => {
    setLabels((l) => ({ ...l, [m.id]: m.display }));
    update((s) => { s.from.ids = Array.from(new Set([...(s.from.ids || []), m.id])); });
    setFind({ text: "", matches: null, error: null });
  };

  const aliases = Object.keys(at);
  const lastAlias = aliases[aliases.length - 1];
  const outputCols = validation && validation.valid ? validation.columns : [];
  const havingFields = outputCols.filter((c) => c.kind !== "entity" || true).map((c) => ({ name: c.key, label: c.label, type: c.type === "list" ? "list" : c.type === "number" ? "number" : "string", unit: c.unit, computed: false }));

  const addStep = (from, o) => update((s) => {
    s.expand = s.expand || [];
    s.expand.push({ alias: uniqueAlias(s, o.to), from, relation: o.relation, direction: o.direction, to: o.to, required: false });
  });
  const findPaths = async () => {
    if (!pathHelper.target) return;
    const r = await api.paths(at[lastAlias], pathHelper.target);
    setPathHelper({ ...pathHelper, paths: r });
  };
  const addPath = (path) => update((s) => {
    s.expand = s.expand || [];
    let from = lastAlias;
    path.forEach((p) => { const alias = uniqueAlias(s, p.to); s.expand.push({ alias, from, relation: p.relation, direction: p.direction, to: p.to, required: false }); from = alias; });
  });

  const save = async (asNew) => {
    const name = meta.name.trim();
    if (!name) { setSaveMsg({ error: "Give the query a name first." }); return; }
    try {
      const q = await api.save(name, spec, meta.description, asNew ? null : meta.savedId);
      setMeta({ ...meta, savedId: q.id }); setSaveMsg({ ok: asNew || !meta.savedId ? "Saved to Saved queries." : "Saved query updated." });
    } catch (e) { setSaveMsg({ error: e.message, payload: e.payload }); }
  };

  const applyJson = () => {
    try { const p = JSON.parse(jsonText); setSpec(p); setJsonText(null); setSaveMsg(null); }
    catch (e) { setSaveMsg({ error: `Invalid JSON: ${e.message}` }); }
  };

  const loadPreset = (id) => {
    const p = presets.find((x) => x.id === id);
    if (p) { setSpec(clone(p.spec)); setMeta({ savedId: null, name: p.title, description: p.description }); setResult(null); setError(null); }
  };

  const pickAmbiguity = (refText, id) => {
    const next = clone(spec);
    next.from.refs = (next.from.refs || []).filter((r) => r !== refText);
    next.from.ids = Array.from(new Set([...(next.from.ids || []), id]));
    setSpec(next); run(next, 0, true);
  };

  const subjectFields = fieldsOf(schema, entity, { contacts });
  const grouped = (spec.measures && spec.measures.length > 0) || spec.group_by !== undefined;

  return (
    <div>
      <div className="page-head">
        <div><h1>Query builder</h1>
          <div className="muted">Pick a starting entity, follow relationships, filter, calculate, and read the result. Every query runs on the same server-side engine.</div></div>
        <select aria-label="Load an example" value="" onChange={(e) => loadPreset(e.target.value)}>
          <option value="">Load an example query…</option>
          {presets.map((p) => <option key={p.id} value={p.id}>{p.category}: {p.title}</option>)}
        </select>
      </div>

      <div className="builder">
        <div className="stack">
          <Section title="1. Start with" hint="The starting records are the rows of the result (or the groups, if you group by them).">
            <div className="row">
              <select aria-label="Starting entity" value={entity} onChange={(e) => changeEntity(e.target.value)}>
                {Object.values(schema.entities).map((e) => <option key={e.type} value={e.type}>{e.label} ({e.count})</option>)}
              </select>
              <span className="muted small">{(spec.from.ids || []).length || (spec.from.refs || []).length ? "Limited to the records below" : `All ${schema.entities[entity].plural.toLowerCase()}`}</span>
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <input type="search" placeholder={`Find a specific ${schema.entities[entity].label.toLowerCase()} by name, number, hostname, IP or ID`}
                aria-label="Find record" style={{ minWidth: 300, flex: 1 }} value={find.text}
                onChange={(e) => setFind({ ...find, text: e.target.value })} onKeyDown={(e) => e.key === "Enter" && doFind()} />
              <button className="btn" onClick={doFind}>Find</button>
            </div>
            {find.error && <ErrorBox error={find.error} />}
            {find.matches && (
              <div className="stack" style={{ marginTop: 8 }}>
                {find.matches.status === "none" && <div className="notice">Nothing matches “{find.matches.query}”.</div>}
                {find.matches.status === "ambiguous" && <div className="notice">“{find.matches.query}” matches {find.matches.matches.length} records. Pick the one you mean.</div>}
                {find.matches.matches.slice(0, 12).map((m) => (
                  <div className="row between node" key={m.id}>
                    <span><b>{m.display}</b> <span className="faint small">{m.id} · {m.match_type} match on {m.matched_fields.join(", ")}</span></span>
                    <button className="btn sm" onClick={() => addId(m)}>Add</button>
                  </div>))}
              </div>
            )}
            <div className="row" style={{ marginTop: 8 }}>
              {(spec.from.ids || []).map((id) => (
                <span className="chip" key={id}>{labels[id] || id}<button aria-label={`Remove ${id}`} onClick={() => update((s) => { s.from.ids = s.from.ids.filter((x) => x !== id); if (!s.from.ids.length) delete s.from.ids; })}>×</button></span>))}
              {(spec.from.refs || []).map((r) => (
                <span className="chip plain" key={r}>“{r}” (text reference)<button aria-label={`Remove ${r}`} onClick={() => update((s) => { s.from.refs = s.from.refs.filter((x) => x !== r); if (!s.from.refs.length) delete s.from.refs; })}>×</button></span>))}
            </div>
          </Section>

          <Section title="2. Select starting records where" hint="Chooses which starting records are included. Related records reached in step 3 are not limited by this filter, so totals can span every related record.">
            <ConditionRoot value={spec.where} etype={entity} fields={subjectFields}
              onChange={(n) => update((s) => { if (n) s.where = n; else delete s.where; })} emptyLabel="No filter: every starting record is included." />
          </Section>

          <Section title="3. Follow relationships" hint="Each step moves from records found so far to related records. Add several steps to traverse paths, or branch from different records.">
            <div className="stack">
              {(spec.expand || []).map((st, i) => (
                <div className="node stack" key={i}>
                  <div className="row between">
                    <span className="small muted">Step {i + 1}, from <b>{st.from || "subject"}</b> as <b>{st.alias}</b></span>
                  </div>
                  <StepPicker fromType={at[st.from || "subject"]} step={st}
                    onChange={(n) => update((s) => { s.expand[i] = { ...s.expand[i], ...n }; })}
                    onRemove={() => setSpec(prune({ ...spec, expand: spec.expand.filter((_, j) => j !== i) }))}>
                    <label className="small muted row" style={{ gap: 4 }}>
                      <input type="checkbox" checked={!!st.required} onChange={(e) => update((s) => { s.expand[i].required = e.target.checked; })} />
                      only keep records that have one
                    </label>
                    {st.filter
                      ? <button className="btn sm" onClick={() => update((s) => { delete s.expand[i].filter; })}>Remove filter</button>
                      : <button className="btn sm" onClick={() => update((s) => { const f = fieldsOf(schema, st.to, { contacts })[0]; s.expand[i].filter = { op: "and", conditions: [{ field: f.name, op: "eq", value: "" }] }; })}>Filter these records</button>}
                  </StepPicker>
                  {st.filter && <ConditionRoot value={st.filter} etype={st.to} fields={fieldsOf(schema, st.to, { contacts })}
                    onChange={(n) => update((s) => { if (n) s.expand[i].filter = n; else delete s.expand[i].filter; })} />}
                </div>
              ))}
              <div className="row">
                <AddStep spec={spec} aliases={aliases} at={at} onAdd={addStep} />
              </div>
              <div className="row">
                <select aria-label="Reach entity" value={pathHelper.target} onChange={(e) => setPathHelper({ target: e.target.value, paths: null })}>
                  <option value="">Reach another entity automatically…</option>
                  {Object.values(schema.entities).filter((e) => e.type !== at[lastAlias]).map((e) => <option key={e.type} value={e.type}>{e.label}</option>)}
                </select>
                <button className="btn sm" disabled={!pathHelper.target} onClick={findPaths}>Show shortest paths</button>
              </div>
              {pathHelper.paths && (
                <div className="stack">
                  {pathHelper.paths.paths.length === 0 && <div className="notice">No relationship path connects these entities.</div>}
                  {pathHelper.paths.ambiguous && <div className="notice">Several equally short paths exist; choose the one that matches your question.</div>}
                  {pathHelper.paths.paths.map((p, i) => (
                    <div className="row between node" key={i}>
                      <span className="small">{[at[lastAlias], ...p.map((x) => x.to)].join("  ›  ")}</span>
                      <button className="btn sm" onClick={() => { addPath(p); setPathHelper({ target: "", paths: null }); }}>Add path</button>
                    </div>))}
                </div>
              )}
            </div>
          </Section>

          <Section title="4. Calculate" hint="Each calculation works on the distinct records of its source, so a record reached by several paths is counted once. Without a filter it covers every related record found in step 3."
            actions={<button className="btn sm" onClick={() => update((s) => { s.measures = s.measures || []; s.measures.push({ fn: "count", alias: lastAlias }); })}>Add calculation</button>}>
            {(spec.measures || []).length === 0 && <div className="muted">No calculations. The result lists records.</div>}
            <div className="stack">
              {(spec.measures || []).map((m, i) => {
                const mt = at[m.alias || "subject"];
                const setM = (patch) => update((s) => { s.measures[i] = { ...s.measures[i], ...patch }; Object.keys(patch).forEach((k) => patch[k] === undefined && delete s.measures[i][k]); });
                return (
                  <div className="node stack" key={i}>
                    <div className="row">
                      <select aria-label="Calculation" value={m.fn} onChange={(e) => setM({ fn: e.target.value, field: undefined })}>
                        {schema.aggregations.map((a) => <option key={a.name} value={a.name}>{a.label}</option>)}
                      </select>
                      <span className="muted">of</span>
                      <AliasSelect spec={spec} value={m.alias || "subject"} onChange={(a) => setM({ alias: a, field: undefined, filter: undefined })} />
                      <FieldSelect etype={mt} value={m.field} numeric={NUMERIC_FNS.includes(m.fn)} allowEntity={!NUMERIC_FNS.includes(m.fn)}
                        entityLabel={m.fn === "collect" ? "Record names" : "Number of records"} onChange={(f) => setM({ field: f })} />
                      <input type="text" aria-label="Result name" placeholder="result name (optional)" value={m.name || ""} style={{ width: 160 }}
                        onChange={(e) => setM({ name: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "_") || undefined })} />
                      <button className="btn ghost sm" onClick={() => update((s) => { s.measures.splice(i, 1); })}>Remove</button>
                    </div>
                    <div className="row">
                      {m.filter
                        ? <button className="btn sm" onClick={() => setM({ filter: undefined })}>Remove scope filter</button>
                        : <button className="btn sm" onClick={() => { const f = fieldsOf(schema, mt, { contacts })[0]; setM({ filter: { op: "and", conditions: [{ field: f.name, op: "eq", value: "" }] } }); }}>Restrict this calculation to matching records</button>}
                      <span className="small muted">{m.filter ? "Only records matching this filter are calculated." : "Scope: all related records."}</span>
                    </div>
                    {m.filter && <ConditionRoot value={m.filter} etype={mt} fields={fieldsOf(schema, mt, { contacts })} onChange={(n) => setM({ filter: n })} />}
                  </div>
                );
              })}
            </div>
          </Section>

          <Section title="5. Group results by" hint="Choose what each result row represents. Leave empty with calculations to get one overall total."
            actions={<span className="row">
              <button className="btn sm" onClick={() => update((s) => { s.group_by = [...(s.group_by || []), { alias: "subject" }]; })}>Add grouping</button>
              {spec.group_by !== undefined && <button className="btn ghost sm" onClick={() => update((s) => { delete s.group_by; })}>Clear</button>}
            </span>}>
            {spec.group_by === undefined && <div className="muted">{(spec.measures || []).length ? "One overall total." : "No grouping."}</div>}
            <div className="stack">
              {(spec.group_by || []).map((d, i) => (
                <div className="row" key={i}>
                  <AliasSelect spec={spec} value={d.alias} label="Group alias" onChange={(a) => update((s) => { s.group_by[i] = { alias: a }; })} />
                  <FieldSelect etype={at[d.alias]} value={d.field} allowEntity disallowList entityLabel="Each record" onChange={(f) => update((s) => { s.group_by[i] = f ? { alias: d.alias, field: f } : { alias: d.alias }; })} />
                  <button className="btn ghost sm" onClick={() => update((s) => { s.group_by.splice(i, 1); })}>Remove</button>
                </div>))}
            </div>
          </Section>

          {grouped && (
            <Section title="6. Keep groups where" hint="Filters the calculated result, for example only people with more than one RAC.">
              <ConditionRoot value={spec.having} etype={null} fields={havingFields} allowExists={false} emptyLabel="Keep every group."
                onChange={(n) => update((s) => { if (n) s.having = n; else delete s.having; })} />
            </Section>
          )}

          <Section title={grouped ? "7. Extra columns" : "6. Columns to show"} hint={grouped ? "Group columns and calculations are always shown. Add attributes of grouped records." : "Choose the attributes to display. Leave empty to show each record's name."}
            actions={<button className="btn sm" onClick={() => update((s) => { s.select = [...(s.select || []), { alias: "subject" }]; })}>Add column</button>}>
            <div className="stack">
              {(spec.select || []).map((c, i) => (
                <div className="row" key={i}>
                  <AliasSelect spec={spec} value={c.alias} label="Column source" onChange={(a) => update((s) => { s.select[i] = { alias: a }; })} />
                  <FieldSelect etype={at[c.alias]} value={c.field} allowEntity entityLabel="Record name" onChange={(f) => update((s) => { s.select[i] = f ? { alias: c.alias, field: f } : { alias: c.alias }; })} />
                  <button className="btn ghost sm" onClick={() => update((s) => { s.select.splice(i, 1); if (!s.select.length) delete s.select; })}>Remove</button>
                </div>))}
              <div className="row">
                {[["compare", "Show side-by-side comparison"], ["distinct", "Remove duplicate rows"]].map(([k, l]) => (
                  <label key={k} className="row small" style={{ gap: 4 }}><input type="checkbox" checked={!!spec[k]} onChange={(e) => update((s) => { if (e.target.checked) s[k] = true; else delete s[k]; })} />{l}</label>))}
              </div>
            </div>
          </Section>

          <Section title={grouped ? "8. Sort and limit" : "7. Sort and limit"} hint="Sort descending and limit for a top N, ascending for a bottom N. Missing values always sort last."
            actions={<button className="btn sm" disabled={!outputCols.length} onClick={() => update((s) => { s.order_by = [...(s.order_by || []), { by: outputCols[outputCols.length - 1].key, dir: "desc" }]; })}>Add sort</button>}>
            <div className="stack">
              {(spec.order_by || []).map((o, i) => (
                <div className="row" key={i}>
                  <select aria-label="Sort by" value={o.by} onChange={(e) => update((s) => { s.order_by[i].by = e.target.value; })}>
                    {outputCols.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
                    {!outputCols.find((c) => c.key === o.by) && <option value={o.by}>{o.by}</option>}
                  </select>
                  <select aria-label="Direction" value={o.dir || "asc"} onChange={(e) => update((s) => { s.order_by[i].dir = e.target.value; })}>
                    <option value="asc">Lowest first</option><option value="desc">Highest first</option>
                  </select>
                  <button className="btn ghost sm" onClick={() => update((s) => { s.order_by.splice(i, 1); if (!s.order_by.length) { delete s.order_by; delete s.rank; } })}>Remove</button>
                </div>))}
              <div className="row">
                <label className="row small" style={{ gap: 6 }}>Limit to
                  <input type="number" min="1" style={{ width: 90 }} placeholder="all" value={spec.limit || ""} onChange={(e) => update((s) => { if (e.target.value) s.limit = Number(e.target.value); else delete s.limit; })} /> rows
                </label>
                <label className="row small" style={{ gap: 4 }}><input type="checkbox" disabled={!(spec.order_by || []).length} checked={!!spec.rank} onChange={(e) => update((s) => { if (e.target.checked) s.rank = true; else delete s.rank; })} />Add rank column</label>
              </div>
            </div>
          </Section>
        </div>

        <div className="side stack">
          <div className="card stack">
            <div className="row">
              <button className="btn primary" onClick={() => run()} disabled={running || (validation && !validation.valid)}>{running ? "Running…" : "Run query"}</button>
              <button className="btn" onClick={() => { setSpec(clone(DEFAULT)); setMeta({ savedId: null, name: "", description: "" }); setResult(null); setError(null); }}>Start over</button>
            </div>
            {validation && validation.valid && <div className="small" style={{ color: "var(--blue-deep)" }}>The query is valid and will produce {validation.columns.length} column{validation.columns.length === 1 ? "" : "s"}.</div>}
            {validation && !validation.valid && (
              <div className="stack">{validation.issues.slice(0, 6).map((i, n) => (
                <div className="issue" key={n}>{i.message}{i.path && <div className="small"><code>{i.path}</code></div>}{i.hint && <div className="small">{i.hint}</div>}</div>))}
                {validation.issues.length > 6 && <div className="small muted">…and {validation.issues.length - 6} more.</div>}</div>
            )}
            <div className="stack">
              <input type="text" aria-label="Query name" placeholder="Name this query to save it" value={meta.name} onChange={(e) => setMeta({ ...meta, name: e.target.value })} />
              <div className="row">
                <button className="btn sm" onClick={() => save(true)}>Save as new</button>
                <button className="btn sm" disabled={!meta.savedId} onClick={() => save(false)}>Update saved query</button>
              </div>
              {saveMsg && (saveMsg.error ? <ErrorBox error={{ message: saveMsg.error, payload: saveMsg.payload }} /> : <div className="small" style={{ color: "var(--blue-deep)" }}>{saveMsg.ok}</div>)}
            </div>
          </div>
          <div className="card stack">
            <div className="row between"><h3 style={{ margin: 0 }}>Query structure</h3>
              {jsonText === null
                ? <button className="btn sm" onClick={() => setJsonText(JSON.stringify(spec, null, 2))}>Edit JSON</button>
                : <span className="row"><button className="btn sm primary" onClick={applyJson}>Apply</button><button className="btn sm" onClick={() => setJsonText(null)}>Cancel</button></span>}
            </div>
            {jsonText === null
              ? <pre className="json" aria-label="Query specification">{JSON.stringify(spec, null, 2)}</pre>
              : <textarea rows={18} value={jsonText} onChange={(e) => setJsonText(e.target.value)} aria-label="Edit query JSON" />}
            <div className="small muted">The same JSON is what the API executes. Copy it to reuse the query anywhere.</div>
          </div>
        </div>
      </div>

      {result && result.status !== "ambiguous" && !error && (
        <div className="row" style={{ marginTop: 12, alignItems: "center", gap: 8, flexWrap: "wrap" }} aria-label="Download report">
          <b>Download report</b>
          {["xlsx", "pdf"].map((f) => (
            <button key={f} className="btn sm" disabled={!!reportBusy} onClick={async () => {
              setReportBusy(f); setReportMsg(null);
              try { const n = await downloadReport("/api/query/report", { spec: result.spec || spec, format: f, name: meta.name || spec.title || "query" }); setReportMsg({ ok: true, text: `Downloaded ${n}` }); }
              catch (e) { setReportMsg({ ok: false, text: e.message }); } finally { setReportBusy(null); }
            }}>{reportBusy === f ? "Preparing…" : f === "xlsx" ? "Excel (.xlsx)" : "PDF (.pdf)"}</button>))}
          {reportMsg && <span className={"small " + (reportMsg.ok ? "muted" : "")} role="status">{reportMsg.text}</span>}
          <span className="small faint">The report contains the query definition and the full result.</span>
        </div>)}
      <div style={{ marginTop: 18 }}>
        <ResultView result={result} error={error} loading={running} onOpenEntity={onOpenEntity} onPickAmbiguity={pickAmbiguity}
          onPage={(offset) => run(result && result.spec ? result.spec : spec, offset, false)} />
      </div>
    </div>
  );
}

function AddStep({ spec, aliases, at, onAdd }) {
  const { schema } = useSchema();
  const [from, setFrom] = useState("");
  const src = from || aliases[aliases.length - 1];
  const opts = relOptions(schema, at[src]);
  return (
    <>
      <span className="muted small">Add a step from</span>
      <AliasSelect spec={spec} value={src} onChange={setFrom} label="Add step from" />
      <select aria-label="Add relationship" value="" onChange={(e) => { const o = opts.find((x) => `${x.direction}|${x.relation}|${x.to}` === e.target.value); if (o) onAdd(src, o); }}>
        <option value="">Choose relationship…</option>
        {opts.map((o) => <option key={`${o.direction}|${o.relation}|${o.to}`} value={`${o.direction}|${o.relation}|${o.to}`}>{schema.entities[o.to].plural} - {o.label}</option>)}
      </select>
    </>
  );
}
