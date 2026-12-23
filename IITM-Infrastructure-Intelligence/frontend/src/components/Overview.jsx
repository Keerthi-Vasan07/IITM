import React from "react";
import { api } from "../api.js";
import { ErrorBox, Loading, StatusBadge, useAsync } from "./common.jsx";

function Metric({ c, onClick }) {
  const none = c.status === "unsupported" || c.value === null;
  return (
    <div className={`card metric ${onClick ? "clickable" : ""}`} onClick={onClick} role={onClick ? "button" : undefined} tabIndex={onClick ? 0 : undefined}
      onKeyDown={(e) => onClick && e.key === "Enter" && onClick()}>
      <div className="row between"><div className="l">{c.label}</div>{c.status !== "complete" && <StatusBadge status={c.status} />}</div>
      <div className="v">{none ? <span className="faint">Not recorded</span> : Number(c.value).toLocaleString()}{!none && c.unit && <span className="u">{c.unit}</span>}</div>
      {c.note && <div className="small muted" style={{ marginTop: 4 }}>{c.note}</div>}
    </div>
  );
}

export default function Overview({ onQuery }) {
  const { loading, data, error } = useAsync(() => api.overview(), []);
  if (loading) return <Loading what="overview" />;
  if (error) return <ErrorBox error={error} />;
  const rackKey = (r, k) => r[`subject.${k}`];
  const entityCards = data.cards.filter((c) => c.entity);
  const capCards = data.cards.filter((c) => !c.entity);
  const open = (entity) => onQuery({ version: 1, title: `All ${entity}`, from: { entity } }, true);
  return (
    <div className="stack">
      <div className="page-head"><div><h1>Overview</h1>
        <div className="muted">Every figure below is calculated by the query engine from the loaded dataset (version {data.data_version}).</div></div></div>
      <div className="grid cols-4">{entityCards.map((c) => <Metric key={c.key} c={c} onClick={() => open(c.entity)} />)}</div>
      <h2 style={{ marginTop: 22 }}>Capacity and power</h2>
      <div className="grid cols-4">{capCards.map((c) => <Metric key={c.key} c={c} />)}</div>
      <h2 style={{ marginTop: 22 }}>Rack utilisation</h2>
      <div className="grid cols-2">
        {data.racks.map((r) => {
          const total = rackKey(r, "total_u"), used = rackKey(r, "computed_used_u"), missing = rackKey(r, "machines_missing_u_size");
          return (
            <div className="card" key={r._refs.subject}>
              <div className="row between"><h3 style={{ margin: 0 }}>{r.subject}</h3><span className="muted small">{r.machines} machines</span></div>
              <div className="bar" style={{ margin: "10px 0 6px" }} role="img" aria-label={`${rackKey(r, "utilization_pct")}% used`}><i style={{ width: `${Math.min(100, rackKey(r, "utilization_pct") || 0)}%` }} /></div>
              <div className="row between small">
                <span><b>{used}</b> of {total} U used ({rackKey(r, "utilization_pct")}%)</span>
                <span><b>{rackKey(r, "computed_remaining_u")}</b> U remaining</span>
              </div>
              {missing > 0 && <div className="notice" style={{ marginTop: 8 }}>{missing} machine{missing === 1 ? " has" : "s have"} no recorded U size. Recorded rack positions list {rackKey(r, "positions_used_u")} occupied U, so usage may be understated.</div>}
            </div>
          );
        })}
      </div>
      <div className="notice info">Power values are recorded power ratings of the machines, not measured electricity consumption. Attributes that were never recorded (UPS capacity, MCB and DB ratings, PDU socket totals) are shown as not recorded and are never estimated.</div>
    </div>
  );
}
