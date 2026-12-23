import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { cachedValues, fieldsOf, optKey, optText, relOptions, useSchema } from "./schemaUtils.js";

const kindOf = (n) => (n && n.exists ? "exists" : n && n.field !== undefined ? "leaf" : "group");
const clone = (x) => JSON.parse(JSON.stringify(x));
const numberish = (v) => (v !== "" && v !== null && !Number.isNaN(Number(v)) ? Number(v) : v);

function ValueInput({ info, etype, op, value, onChange }) {
  const [options, setOptions] = useState([]);
  useEffect(() => {
    let live = true;
    if (etype && info && info.type === "string" && ["eq", "ne", "in", "not_in"].includes(op) && !info.sensitive) {
      cachedValues(api, etype, info.name).then((v) => live && setOptions(v.slice(0, 100)));
    }
    return () => { live = false; };
  }, [etype, info && info.name, op]);
  if (op === "is_null" || op === "is_not_null") return <span className="small muted">no value needed</span>;
  const listId = `dl-${etype}-${info && info.name}`;
  const isNum = info && info.type === "number";
  if (op === "between") {
    const [a, b] = Array.isArray(value) ? value : ["", ""];
    return (
      <span className="row">
        <input type={isNum ? "number" : "text"} aria-label="From" value={a ?? ""} style={{ width: 100 }} onChange={(e) => onChange([numberish(e.target.value), b])} />
        <span className="muted">and</span>
        <input type={isNum ? "number" : "text"} aria-label="To" value={b ?? ""} style={{ width: 100 }} onChange={(e) => onChange([a, numberish(e.target.value)])} />
      </span>
    );
  }
  if (op === "in" || op === "not_in") {
    return (
      <>
        <input type="text" placeholder="value, value, …" list={listId} style={{ minWidth: 220 }}
          value={Array.isArray(value) ? value.join(", ") : value ?? ""}
          onChange={(e) => onChange(e.target.value.split(",").map((x) => x.trim()).filter(Boolean).map((x) => (isNum ? numberish(x) : x)))} />
        <datalist id={listId}>{options.map((o) => <option key={o} value={String(o)} />)}</datalist>
      </>
    );
  }
  if (info && info.type === "boolean") {
    return <select value={String(value)} onChange={(e) => onChange(e.target.value === "true")}><option value="true">Yes</option><option value="false">No</option></select>;
  }
  return (
    <>
      <input type={isNum ? "number" : "text"} step="any" value={value ?? ""} style={{ minWidth: 160 }} list={listId}
        onChange={(e) => onChange(isNum ? numberish(e.target.value) : e.target.value)} />
      <datalist id={listId}>{options.map((o) => <option key={o} value={String(o)} />)}</datalist>
    </>
  );
}

function Leaf({ node, onChange, onRemove, etype, fields }) {
  const { schema } = useSchema();
  const info = fields.find((f) => f.name === node.field) || fields[0];
  const ops = (schema.operators[(info && info.type) || "string"] || []);
  const set = (patch) => onChange({ ...node, ...patch });
  return (
    <div className="node"><div className="row">
      <select aria-label="Field" value={node.field} onChange={(e) => {
        const f = fields.find((x) => x.name === e.target.value);
        const allowed = schema.operators[f.type] || [];
        set({ field: f.name, op: allowed.includes(node.op) ? node.op : allowed[0], value: undefined });
      }}>
        {fields.map((f) => <option key={f.name} value={f.name}>{f.label}{f.unit ? ` (${f.unit})` : ""}</option>)}
      </select>
      <select aria-label="Operator" value={node.op} onChange={(e) => {
        const op = e.target.value, n = { ...node, op };
        if (op === "is_null" || op === "is_not_null") delete n.value;
        else if (op === "between") n.value = ["", ""];
        else if (op === "in" || op === "not_in") n.value = [];
        else if (Array.isArray(n.value)) n.value = "";
        onChange(n);
      }}>
        {ops.map((o) => <option key={o} value={o}>{schema.operator_labels[o]}</option>)}
      </select>
      <ValueInput info={info} etype={etype} op={node.op} value={node.value} onChange={(v) => set({ value: v })} />
      {info && info.type === "string" && ["eq", "ne", "contains", "starts_with", "ends_with"].includes(node.op) && (
        <label className="small muted row" style={{ gap: 4 }}><input type="checkbox" checked={!!node.case_sensitive} onChange={(e) => set({ case_sensitive: e.target.checked || undefined })} />match case</label>
      )}
      {onRemove && <button className="btn ghost sm" aria-label="Remove condition" onClick={onRemove}>Remove</button>}
    </div></div>
  );
}

// One relationship step: choose from the relationships that exist for `fromType`.
export function StepPicker({ fromType, step, onChange, onRemove, children }) {
  const { schema } = useSchema();
  const opts = relOptions(schema, fromType);
  const cur = step && step.relation ? optKey({ relation: step.relation, direction: step.direction || "forward", to: step.to }) : "";
  return (
    <div className="row">
      <select aria-label="Relationship" value={cur} onChange={(e) => {
        const o = opts.find((x) => optKey(x) === e.target.value);
        onChange({ ...step, relation: o.relation, direction: o.direction, to: o.to, filter: undefined });
      }}>
        {!cur && <option value="">Choose relationship…</option>}
        {opts.map((o) => <option key={optKey(o)} value={optKey(o)} title={`${o.direction} ${o.relation}`}>{optText(schema, o)}</option>)}
      </select>
      {children}
      {onRemove && <button className="btn ghost sm" onClick={onRemove}>Remove step</button>}
    </div>
  );
}

function Exists({ node, onChange, onRemove, etype, depth }) {
  const { schema } = useSchema();
  const e = node.exists;
  const set = (patch) => onChange({ exists: { ...e, ...patch } });
  const typeAt = (i) => (i === 0 ? etype : e.path[i - 1].to);
  const setStep = (i, s) => set({ path: e.path.map((x, j) => (j === i ? s : x)) });
  return (
    <div className="node exists stack">
      <div className="row between">
        <b>Has related records</b>
        {onRemove && <button className="btn ghost sm" onClick={onRemove}>Remove</button>}
      </div>
      {e.path.map((st, i) => (
        <div key={i} className="stack">
          <StepPicker fromType={typeAt(i)} step={st} onChange={(s) => setStep(i, s)}
            onRemove={e.path.length > 1 ? () => set({ path: e.path.filter((_, j) => j !== i) }) : null}>
            {st.filter
              ? <button className="btn sm" onClick={() => setStep(i, { ...st, filter: undefined })}>Remove step filter</button>
              : st.to && <button className="btn sm" onClick={() => setStep(i, { ...st, filter: defaultLeaf(schema, st.to) })}>Filter these records</button>}
          </StepPicker>
          {st.filter && <div style={{ marginLeft: 16 }}><Cond node={st.filter} etype={st.to} fields={fieldsOf(schema, st.to)} depth={depth + 1}
            onChange={(n) => setStep(i, { ...st, filter: n })} onRemove={null} /></div>}
        </div>
      ))}
      <div className="row">
        <button className="btn sm" onClick={() => {
          const last = typeAt(e.path.length);
          const o = relOptions(schema, last)[0];
          if (o) set({ path: [...e.path, { relation: o.relation, direction: o.direction, to: o.to }] });
        }}>Add relationship step</button>
        <label className="small muted row" style={{ gap: 4 }}>at least
          <input type="number" min="0" style={{ width: 64 }} value={e.min_count ?? (e.max_count === undefined ? 1 : 0)} onChange={(ev) => set({ min_count: ev.target.value === "" ? undefined : Number(ev.target.value) })} />
        </label>
        <label className="small muted row" style={{ gap: 4 }}>at most
          <input type="number" min="0" style={{ width: 64 }} placeholder="any" value={e.max_count ?? ""} onChange={(ev) => set({ max_count: ev.target.value === "" ? undefined : Number(ev.target.value) })} />
        </label>
      </div>
      <div className="small muted">Set “at most” to 0 to find records that have none.</div>
    </div>
  );
}

export const defaultLeaf = (schema, etype) => {
  const f = fieldsOf(schema, etype).find((x) => !x.computed && x.type !== "list") || fieldsOf(schema, etype)[0];
  return { field: f.name, op: (schema.operators[f.type] || ["eq"])[0], value: "" };
};
const defaultExists = (schema, etype) => {
  const o = relOptions(schema, etype)[0];
  return { exists: { path: [{ relation: o.relation, direction: o.direction, to: o.to }], min_count: 1 } };
};

export function Cond({ node, onChange, onRemove, etype, fields, depth = 0, allowExists = true }) {
  const { schema } = useSchema();
  const kind = kindOf(node);
  if (kind === "leaf") return <Leaf node={node} onChange={onChange} onRemove={onRemove} etype={etype} fields={fields} />;
  if (kind === "exists") return <Exists node={node} onChange={onChange} onRemove={onRemove} etype={etype} depth={depth} />;
  const conds = node.conditions || [];
  const setChild = (i, c) => onChange({ ...node, conditions: conds.map((x, j) => (j === i ? c : x)) });
  const blank = () => (fields.length ? { field: fields[0].name, op: (schema.operators[fields[0].type] || ["eq"])[0], value: "" } : null);
  return (
    <div className="node group stack">
      <div className="row between">
        <span className="row">
          <select aria-label="Combine with" value={node.op} onChange={(e) => onChange({ ...node, op: e.target.value })}>
            <option value="and">All of these (AND)</option><option value="or">Any of these (OR)</option><option value="not">None of these (NOT)</option>
          </select>
          {node.op === "not" && conds.length > 1 && <span className="small" style={{ color: "var(--red)" }}>NOT takes exactly one condition; nest an AND/OR group inside.</span>}
        </span>
        {onRemove && <button className="btn ghost sm" onClick={onRemove}>Remove group</button>}
      </div>
      {conds.map((c, i) => (
        <Cond key={i} node={c} etype={etype} fields={fields} depth={depth + 1} allowExists={allowExists}
          onChange={(n) => setChild(i, n)} onRemove={() => onChange({ ...node, conditions: conds.filter((_, j) => j !== i) })} />
      ))}
      <div className="row">
        <button className="btn sm" disabled={!fields.length} onClick={() => onChange({ ...node, conditions: [...conds, blank()] })}>Add condition</button>
        <button className="btn sm" onClick={() => onChange({ ...node, conditions: [...conds, { op: "and", conditions: [blank()] }] })}>Add group</button>
        {allowExists && etype && relOptions(schema, etype).length > 0 && (
          <button className="btn sm" onClick={() => onChange({ ...node, conditions: [...conds, defaultExists(schema, etype)] })}>Add relationship condition</button>
        )}
      </div>
    </div>
  );
}

// Root wrapper: handles the "no filter yet" state.
export function ConditionRoot({ value, onChange, etype, fields, allowExists = true, emptyLabel = "No filter" }) {
  const { schema } = useSchema();
  if (!value) {
    return (
      <div className="row between">
        <span className="muted">{emptyLabel}</span>
        <button className="btn sm" disabled={!fields.length} onClick={() => onChange({ op: "and", conditions: [defaultLeaf2(schema, etype, fields)] })}>Add filter</button>
      </div>
    );
  }
  const root = kindOf(value) === "group" ? value : { op: "and", conditions: [clone(value)] };
  return (
    <div className="stack">
      <Cond node={root} etype={etype} fields={fields} onChange={(n) => onChange(n)} allowExists={allowExists} />
      <button className="btn ghost sm" onClick={() => onChange(undefined)}>Clear all filters</button>
    </div>
  );
}
const defaultLeaf2 = (schema, etype, fields) => ({ field: fields[0].name, op: (schema.operators[fields[0].type] || ["eq"])[0], value: "" });
