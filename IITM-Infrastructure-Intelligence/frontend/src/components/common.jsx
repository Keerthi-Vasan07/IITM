import React, { useEffect, useState } from "react";

export function fmt(v) {
  if (v === null || v === undefined || v === "") return <span className="null">—</span>;
  if (typeof v === "number") return v.toLocaleString(undefined, { maximumFractionDigits: 4 });
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (Array.isArray(v)) return v.length ? v.join(", ") : <span className="null">—</span>;
  return String(v);
}
export const fmtText = (v) => (v === null || v === undefined ? "" : Array.isArray(v) ? v.join(", ") : String(v));

export function StatusBadge({ status }) {
  const map = {
    complete: ["blue", "Verified"], partial: ["amber", "Partial"], unsupported: ["grey", "Not recorded"],
    counted: ["blue", "Counted"],
  };
  const [cls, label] = map[status] || ["grey", status];
  return <span className={`badge ${cls}`}>{label}</span>;
}

export function Tabs({ value, onChange, items }) {
  return (
    <div className="tabs" role="tablist">
      {items.map(([k, label]) => (
        <button key={k} role="tab" aria-selected={value === k} onClick={() => onChange(k)}>{label}</button>
      ))}
    </div>
  );
}

export function Loading({ what = "data" }) { return <div className="empty">Loading {what}…</div>; }
export function ErrorBox({ error }) {
  if (!error) return null;
  const issues = error.payload && error.payload.issues;
  return (
    <div className="stack">
      {issues ? issues.map((i, n) => (
        <div className="issue" key={n}><b>{i.code}</b> {i.path && <code>{i.path}</code>} {i.message}
          {i.hint && <div className="small" style={{ marginTop: 2 }}>{i.hint}</div>}</div>
      )) : <div className="issue">{error.message}</div>}
    </div>
  );
}

export function useAsync(fn, deps) {
  const [state, set] = useState({ loading: true, data: null, error: null });
  useEffect(() => {
    let live = true;
    set((s) => ({ ...s, loading: true, error: null }));
    fn().then((d) => live && set({ loading: false, data: d, error: null }),
              (e) => live && set({ loading: false, data: null, error: e }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return state;
}

export function Chain({ items, onOpen }) {
  return (
    <div className="chain">
      {items.map((r, i) => (
        <React.Fragment key={i}>
          {i > 0 && <span className="arrow" aria-hidden>›</span>}
          <button className="node-chip" onClick={() => onOpen && onOpen(r.id)} title={`${r.type} ${r.id}`}>
            {r.display}<small>{r.type}</small>
          </button>
        </React.Fragment>
      ))}
    </div>
  );
}

// Horizontal bar chart (pure SVG). Values come from the API; this only scales them to pixels.
export function BarChart({ data, unit, height = 22, labelWidth = 150 }) {
  const rows = data.filter((d) => typeof d.value === "number");
  if (!rows.length) return <div className="empty small">No numeric values to chart.</div>;
  const max = Math.max(...rows.map((d) => d.value), 0) || 1;
  const W = 560, h = rows.length * (height + 6) + 6;
  return (
    <svg className="svg-chart" viewBox={`0 0 ${W} ${h}`} width="100%" role="img" aria-label="Bar chart">
      {rows.map((d, i) => {
        const y = 6 + i * (height + 6), w = Math.max(2, ((W - labelWidth - 90) * d.value) / max);
        return (
          <g key={i}>
            <text x={labelWidth - 8} y={y + height / 2 + 4} textAnchor="end">{String(d.label).slice(0, 24)}</text>
            <rect x={labelWidth} y={y} width={w} height={height} rx="4" fill="#2f6fed" opacity={d.muted ? 0.35 : 0.9} />
            <text x={labelWidth + w + 6} y={y + height / 2 + 4}>{d.value.toLocaleString(undefined, { maximumFractionDigits: 2 })}{unit ? ` ${unit}` : ""}</text>
          </g>
        );
      })}
    </svg>
  );
}
