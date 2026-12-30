import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { openRecord, viewIn3D } from "../nav.js";
import { ErrorBox, Loading, Tabs, fmt } from "./common.jsx";
import MachineEditor from "./MachineEditor.jsx";
import { useSchema } from "./schemaUtils.js";

const S = "subject";
const M_RAC = { relation: "INSTALLED_IN", direction: "forward", to: "RAC", alias: "rac", from: S };
const M_OWNER = { relation: "ASSOCIATED_WITH", direction: "reverse", to: "PERSON", alias: "owner", from: S };
const M_OF_P = { relation: "ASSOCIATED_WITH", direction: "forward", to: "MACHINE", alias: "machine" };
const M_IN_R = { relation: "INSTALLED_IN", direction: "reverse", to: "MACHINE", alias: "machine" };
const M_ON_PDU = { relation: "CONNECTED_TO_PDU", direction: "reverse", to: "MACHINE", alias: "machine" };
const m = (name, fn, field) => ({ name, fn, alias: "machine", ...(field ? { field } : {}) });

const TABS = [
  ["MACHINE", "Server inventory", (c) => ({ from: { entity: "MACHINE" }, expand: [M_RAC, M_OWNER],
    select: [{ alias: S }, { alias: "rac" }, { alias: "owner" }, ...["hostname", "ip_address", "machine_model", "positions", "memory_in_gb", "storage_in_tb", "power_watts"].map((f) => ({ alias: S, field: f }))] })],
  ["PERSON", "People and ownership", (c) => ({ from: { entity: "PERSON" }, expand: [M_OF_P], group_by: [S],
    select: [{ alias: S, field: "department" }, { alias: S, field: "source_sheet" }, ...(c ? ["email", "mobile_no"].map((f) => ({ alias: S, field: f })) : [])],
    measures: [m("machines", "count"), m("power_w", "sum", "power_watts")] })],
  ["RAC", "RAC management", () => ({ from: { entity: "RAC" }, expand: [M_IN_R], group_by: [S],
    select: ["total_u", "computed_used_u", "computed_remaining_u", "utilization_pct"].map((f) => ({ alias: S, field: f })),
    measures: [m("machines", "count"), m("power_w", "sum", "power_watts")] })],
  ["PDU", "PDU and power", () => ({ from: { entity: "PDU" }, expand: [M_ON_PDU], group_by: [S],
    select: ["source_sheet", "used_sockets", "total_sockets"].map((f) => ({ alias: S, field: f })), measures: [m("machines", "count"), m("power_w", "sum", "power_watts")] })],
  ["UPS", "UPS", () => ({ from: { entity: "UPS" }, select: [{ alias: S }, { alias: S, field: "battery_banks" }, { alias: S, field: "source_sheet" }] })],
  ["MCB", "MCB", () => ({ from: { entity: "MCB" }, select: [{ alias: S }, { alias: S, field: "source_sheet" }] })],
  ["DB", "DB", () => ({ from: { entity: "DB" }, select: [{ alias: S }, { alias: S, field: "source_sheet" }] })],
  ["SOCKET", "Sockets", () => ({ from: { entity: "SOCKET" }, select: [{ alias: S }, { alias: S, field: "source_sheet" }] })],
];

export default function Inventory({ initial = "MACHINE" }) {
  const { contacts } = useSchema();
  const [tab, setTab] = useState(initial);
  const [state, setState] = useState({ loading: true, result: null, error: null });
  const [filter, setFilter] = useState("");
  const [sort, setSort] = useState({ key: null, dir: 1 });
  const [edit, setEdit] = useState(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let live = true;
    const spec = TABS.find((t) => t[0] === tab)[2](contacts);
    setState({ loading: true, result: null, error: null });
    api.execute({ ...spec, title: `Inventory: ${tab}` }, { size: 1000 }, { record: false, include_supporting: false })
      .then((r) => live && setState({ loading: false, result: r, error: null }), (e) => live && setState({ loading: false, result: null, error: e }));
    return () => { live = false; };
  }, [tab, tick, contacts]);

  const rows = useMemo(() => {
    const r = (state.result && state.result.rows) || [];
    const f = filter.trim().toLowerCase();
    let out = f ? r.filter((x) => Object.entries(x).some(([k, v]) => !k.startsWith("_") && String(Array.isArray(v) ? v.join(" ") : v ?? "").toLowerCase().includes(f))) : r;
    if (sort.key) out = [...out].sort((a, b) => {
      const x = a[sort.key], y = b[sort.key];
      if (x == null || x === "") return 1; if (y == null || y === "") return -1;
      return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true })) * sort.dir;
    });
    return out;
  }, [state.result, filter, sort]);

  const cols = (state.result && state.result.columns) || [];
  const key = (r) => (r._refs && r._refs.subject) || null;
  const reload = useCallback(() => setTick((t) => t + 1), []);

  return (
    <div className="stack">
      <div className="page-head"><div><h1>Inventory</h1><div className="muted">Browse, search and sort every record. “View in 3D” flies to it; machines can be edited in place.</div></div>
        <input type="search" placeholder="Filter this table…" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter table" style={{ minWidth: 260 }} /></div>
      <div className="card">
        <Tabs value={tab} onChange={(t) => { setTab(t); setSort({ key: null, dir: 1 }); setFilter(""); }} items={TABS.map((t) => [t[0], t[1]])} />
        {state.loading ? <Loading what="records" /> : state.error ? <ErrorBox error={state.error} /> : rows.length === 0 ? <div className="empty">No records match.</div> : (
          <div className="table-wrap" style={{ maxHeight: "68vh" }}>
            <table className="t">
              <thead><tr>{cols.map((c) => (
                <th key={c.key} className={c.type === "number" ? "num" : ""}><button className="thbtn" onClick={() => setSort((s) => ({ key: c.key, dir: s.key === c.key ? -s.dir : 1 }))}>
                  {c.label}{c.unit ? ` (${c.unit})` : ""}{sort.key === c.key ? (sort.dir === 1 ? " ▲" : " ▼") : ""}</button></th>))}<th /></tr></thead>
              <tbody>{rows.map((r, i) => {
                const id = key(r);
                return (
                  <tr key={id || i}>
                    {cols.map((c) => {
                      const v = r[c.key], ref = r._refs && r._refs[c.key];
                      return <td key={c.key} className={c.type === "number" ? "num" : ""}>{v == null || v === "" ? <span className="null">—</span>
                        : ref && c.kind === "entity" ? <button className="link" onClick={() => openRecord(ref)}>{v}</button> : fmt(v)}</td>;
                    })}
                    <td><span className="row" style={{ justifyContent: "flex-end", flexWrap: "nowrap" }}>
                      {id && <button className="btn sm" onClick={() => viewIn3D(id)}>View in 3D</button>}
                      {id && tab === "MACHINE" && <button className="btn sm" onClick={() => setEdit(id)}>Details / edit</button>}
                      {id && <button className="btn sm ghost" onClick={() => openRecord(id)}>Relationships</button>}</span></td>
                  </tr>);
              })}</tbody>
            </table>
          </div>
        )}
        {state.result && <div className="small muted" style={{ marginTop: 8 }}>{rows.length} of {state.result.page.total_rows} record(s).</div>}
      </div>
      {edit && <div className="drawer" role="dialog" aria-label="Machine details"><MachineEditor key={edit} machineId={edit} onClose={() => setEdit(null)} onSaved={reload} showNav={true} /></div>}
    </div>
  );
}
