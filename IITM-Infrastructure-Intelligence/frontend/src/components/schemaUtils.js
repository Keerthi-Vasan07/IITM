import { createContext, useContext } from "react";

export const SchemaCtx = createContext({ schema: null, contacts: false });
export const useSchema = () => useContext(SchemaCtx);

export const fieldsOf = (schema, etype, { contacts = false } = {}) =>
  ((schema && schema.entities[etype] && schema.entities[etype].fields) || []).filter((f) => contacts || !f.sensitive);

export const fieldInfo = (schema, etype, name) => fieldsOf(schema, etype, { contacts: true }).find((f) => f.name === name);

// Relationship choices available from an entity type, discovered from the data model.
export function relOptions(schema, fromType) {
  const out = [];
  for (const r of schema.relationships) {
    if (r.edge_count === 0) continue;
    if (r.source === fromType) out.push({ relation: r.relation, direction: "forward", to: r.target, label: r.forward_label });
    if (r.target === fromType) out.push({ relation: r.relation, direction: "reverse", to: r.source, label: r.reverse_label });
  }
  return out;
}
export const optKey = (o) => `${o.direction}|${o.relation}|${o.to}`;
export const optText = (schema, o) => `${schema.entities[o.to].plural} - ${o.label}`;

// alias -> entity type, derived from the spec's expand steps.
export function aliasTypes(spec) {
  const m = { subject: spec.from.entity };
  (spec.expand || []).forEach((s) => { if (s.alias && s.to) m[s.alias] = s.to; });
  return m;
}

// Drop anything that refers to an alias that no longer exists.
export function prune(spec) {
  const s = JSON.parse(JSON.stringify(spec));
  let changed = true;
  while (changed) {
    changed = false;
    const known = new Set(["subject"]);
    s.expand = (s.expand || []).filter((st) => {
      const ok = known.has(st.from || "subject");
      if (ok) known.add(st.alias); else changed = true;
      return ok;
    });
  }
  const known = new Set(["subject", ...(s.expand || []).map((x) => x.alias)]);
  if (s.group_by) s.group_by = s.group_by.filter((d) => known.has(d.alias));
  s.measures = (s.measures || []).filter((m) => known.has(m.alias || "subject"));
  if (s.select) s.select = s.select.filter((c) => known.has(c.alias));
  return s;
}

export function uniqueAlias(spec, base) {
  const taken = new Set(["subject", ...(spec.expand || []).map((s) => s.alias)]);
  let a = base.toLowerCase(), n = 1;
  while (taken.has(a)) { n += 1; a = `${base.toLowerCase()}_${n}`; }
  return a;
}

const valueCache = new Map();
export async function cachedValues(api, entity, field) {
  const k = `${entity}.${field}`;
  if (!valueCache.has(k)) valueCache.set(k, api.values(entity, field).then((r) => r.values.map((v) => v.value)).catch(() => []));
  return valueCache.get(k);
}
