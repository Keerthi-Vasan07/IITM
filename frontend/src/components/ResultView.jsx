import React, { useMemo, useState } from "react";
import { BarChart, ErrorBox, StatusBadge, Tabs, fmt } from "./common.jsx";
import { useSchema } from "./schemaUtils.js";
import { viewIn3D } from "../nav.js";

const unitOf = (c) => (c.unit ? <span className="unit">{c.unit}</span> : null);

function SupportingTable({ items, unit, onOpen }) {
  if (!items || !items.length) return <div className="small muted">No supporting records.</div>;
  return (
    <div className="table-wrap" style={{ maxHeight: 260 }}>
      <table className="t">
        <thead><tr><th>Record</th><th className="num">Value</th><th>Treatment</th></tr></thead>
        <tbody>
          {items.map((s) => (
            <tr key={s.id}>
              <td><button className="link" onClick={() => onOpen && onOpen(s.id)}>{s.display}</button> <span className="faint small">{s.id}</span></td>
              <td className="num">{fmt(s.value)}{s.value != null && unit ? <span className="unit">{unit}</span> : null}</td>
              <td>{s.status.startsWith("excluded")
                ? <span className="badge amber">{s.status === "excluded_missing" ? "Excluded: no value recorded" : "Excluded: not a number"}</span>
                : <span className="badge blue">{s.status === "included" ? "Included" : s.status === "listed" ? "Listed" : "Counted"}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CalcCard({ c, onOpen }) {
  const [open, setOpen] = useState(false);
  const accounted = c.fn === "count" && !c.field ? null :
    `${c.n_included} of ${c.n_scope} record${c.n_scope === 1 ? "" : "s"} included` + (c.n_excluded ? `, ${c.n_excluded} excluded` : "");
  const value = Array.isArray(c.value) ? (c.value.length ? c.value.join(", ") : "—") : c.value;
  return (
    <div className="card metric" style={{ borderColor: c.status === "partial" ? "#f1d39b" : undefined }}>
      <div className="row between"><div className="l">{c.label}</div><StatusBadge status={c.status} /></div>
      <div className="v">{c.status === "unsupported" ? <span className="faint">Not available</span> : (typeof value === "number" ? value.toLocaleString(undefined, { maximumFractionDigits: 4 }) : value)}
        {c.status !== "unsupported" && c.unit && <span className="u">{c.unit}</span>}</div>
      <div className="small muted" style={{ marginTop: 4 }}>
        {accounted && <div>{accounted}</div>}
        {c.n_filtered_out > 0 && <div>{c.n_filtered_out} outside the measure filter</div>}
        {c.status === "unsupported" && <div>No recorded values exist, so no result is reported.</div>}
      </div>
      <div className="row" style={{ marginTop: 8 }}>
        <button className="btn sm" onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"} calculation</button>
      </div>
      {open && (
        <div className="stack" style={{ marginTop: 10 }}>
          <div className="small"><b>Calculation scope.</b> {c.scope}</div>
          <SupportingTable items={c.supporting} unit={c.unit} onOpen={onOpen} />
          {c.supporting_truncated && <div className="small muted">Supporting list truncated.</div>}
        </div>
      )}
    </div>
  );
}

function Cell({ col, row, onOpen }) {
  const v = row[col.key];
  const ref = row._refs && row._refs[col.key];
  if (v === null || v === undefined || v === "") return <span className="null">—</span>;
  if (ref && (col.kind === "entity")) return <><button className="link" onClick={() => onOpen && onOpen(ref)}>{v}</button> <button className="link3d" title="View in 3D" aria-label={`View ${v} in 3D`} onClick={() => viewIn3D(ref)}>3D</button></>;
  return <>{fmt(v)}{typeof v === "number" ? unitOf(col) : null}</>;
}

function ResultTable({ result, onPage, onOpen }) {
  const [openRow, setOpenRow] = useState(null);
  const cols = result.columns;
  const hasCalc = result.rows.some((r) => r._calc && Object.keys(r._calc).length);
  const { offset, size, total_rows: total } = result.page;
  return (
    <div className="stack">
      <div className="table-wrap">
        <table className="t">
          <thead><tr>
            {hasCalc && <th style={{ width: 28 }} aria-label="Details" />}
            {cols.map((c) => <th key={c.key} className={c.type === "number" ? "num" : ""} title={c.key}>{c.label}</th>)}
          </tr></thead>
          <tbody>
            {result.rows.map((row, i) => {
              const calcs = row._calc ? Object.entries(row._calc) : [];
              const isOpen = openRow === i;
              return (
                <React.Fragment key={i}>
                  <tr className={isOpen ? "open" : ""}>
                    {hasCalc && <td>{calcs.length > 0 && <button className="btn ghost sm" aria-expanded={isOpen} onClick={() => setOpenRow(isOpen ? null : i)}>{isOpen ? "−" : "+"}</button>}</td>}
                    {cols.map((c) => <td key={c.key} className={c.type === "number" ? "num" : ""}><Cell col={c} row={row} onOpen={onOpen} /></td>)}
                  </tr>
                  {isOpen && (
                    <tr className="sub"><td colSpan={cols.length + 1}>
                      <div className="stack">
                        {calcs.map(([name, c]) => {
                          const col = cols.find((x) => x.key === name);
                          return (
                            <div key={name}>
                              <div className="row" style={{ marginBottom: 4 }}>
                                <b>{col ? col.label : name}</b><StatusBadge status={c.status} />
                                <span className="small muted">{c.n_included} included{c.n_excluded ? `, ${c.n_excluded} excluded` : ""}{c.n_filtered_out ? `, ${c.n_filtered_out} outside filter` : ""}</span>
                              </div>
                              <SupportingTable items={c.supporting} unit={c.unit} onOpen={onOpen} />
                            </div>
                          );
                        })}
                      </div>
                    </td></tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="row between small muted">
        <span>{total === 0 ? "No rows" : `Rows ${offset + 1}–${offset + result.page.returned} of ${total}`}</span>
        <span className="row">
          <button className="btn sm" disabled={offset === 0} onClick={() => onPage(Math.max(0, offset - size))}>Previous</button>
          <button className="btn sm" disabled={offset + size >= total} onClick={() => onPage(offset + size)}>Next</button>
        </span>
      </div>
    </div>
  );
}

function ChartTab({ result }) {
  const numeric = result.columns.filter((c) => c.type === "number" && c.kind !== "rank");
  const labelCol = result.columns.find((c) => c.type !== "number" || c.kind === "entity") || result.columns[0];
  const [key, setKey] = useState(numeric[0] && numeric[0].key);
  if (!numeric.length) return <div className="empty">This result has no numeric column to chart.</div>;
  const col = numeric.find((c) => c.key === key) || numeric[0];
  const data = result.rows.slice(0, 40).map((r) => ({ label: r[labelCol.key] ?? "(none)", value: r[col.key] }));
  return (
    <div className="stack">
      <label className="field" style={{ maxWidth: 320 }}>Value
        <select value={col.key} onChange={(e) => setKey(e.target.value)}>{numeric.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select>
      </label>
      <BarChart data={data} unit={col.unit} />
      {result.rows.length > 40 && <div className="small muted">Showing the first 40 rows of this page.</div>}
    </div>
  );
}

function CompareTab({ cmp }) {
  if (!cmp) return null;
  if (cmp.error) return <div className="notice">{cmp.error}</div>;
  return (
    <div className="table-wrap">
      <table className="t">
        <thead><tr><th>Attribute</th>{cmp.labels.map((l, i) => <th key={i}>{l}</th>)}<th>Difference</th></tr></thead>
        <tbody>
          {cmp.metrics.map((m) => (
            <tr key={m.key} style={m.all_equal ? { color: "var(--muted)" } : undefined}>
              <td><b>{m.label}</b>{m.unit ? <span className="unit">{m.unit}</span> : null}</td>
              {m.values.map((v, i) => <td key={i}>{fmt(v)}</td>)}
              <td className="small">{m.all_equal ? "Same" : m.numeric ? `${m.numeric.difference.toLocaleString()} ${m.unit || ""} (highest: ${m.numeric.max_labels.join(", ")})` : "Differs"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function ResultView({ result, error, loading, onPage, onOpenEntity, onPickAmbiguity }) {
  const { schema } = useSchema();
  const [tab, setTab] = useState("table");
  const tabs = useMemo(() => {
    const t = [["table", "Table"], ["chart", "Chart"]];
    if (result && result.comparison) t.push(["compare", "Comparison"]);
    if (result && result.calculations && result.calculations.length) t.push(["calc", "Calculation breakdown"]);
    return t;
  }, [result]);
  if (loading) return <div className="card"><div className="empty">Running query…</div></div>;
  if (error) return <div className="card"><ErrorBox error={error} /></div>;
  if (!result) return <div className="card"><div className="empty">Build a query and select Run. Results, calculation scope and supporting records appear here.</div></div>;

  if (result.status === "ambiguous") {
    return (
      <div className="card stack">
        <h2>Choose which record you mean</h2>
        <p className="muted">{result.message}</p>
        {result.ambiguities.map((a) => (
          <div key={a.query}>
            <div style={{ marginBottom: 6 }}>“{a.query}” matches {a.matches.length} records ({a.match_type}):</div>
            <div className="stack">
              {a.matches.map((m) => (
                <div key={m.id} className="row between node">
                  <span><b>{m.display}</b> <span className="faint small">{m.id} · matched on {m.matched_fields.join(", ")}</span></span>
                  <button className="btn sm primary" onClick={() => onPickAmbiguity && onPickAmbiguity(a.query, m.id)}>Use this one</button>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    );
  }
  const sc = result.scope;
  const active = tabs.some(([k]) => k === tab) ? tab : "table";
  return (
    <div className="stack">
      {result.calculations.length > 0 && (
        <div className="grid cols-4">{result.calculations.map((c) => <CalcCard key={c.name} c={c} onOpen={onOpenEntity} />)}</div>
      )}
      {result.warnings.map((w, i) => <div className="notice" key={i}>{w.message}</div>)}
      <div className="card">
        <div className="row between" style={{ marginBottom: 8 }}>
          <div className="small muted">
            {sc.subjects_selected} of {sc.subjects_considered} {schema.entities[sc.subject_entity].plural.toLowerCase()} selected
            {sc.selection ? <> where <code>{sc.selection}</code></> : null}
            {sc.expansion.length > 0 && <> · expanded through {sc.expansion.length} relationship step{sc.expansion.length === 1 ? "" : "s"}</>}
            {" "}· {result.meta.elapsed_ms} ms{result.meta.cache_hit ? " (cached)" : ""}
          </div>
        </div>
        <Tabs value={active} onChange={setTab} items={tabs} />
        {active === "table" && (result.empty
          ? <div className="empty">No records match this query. Loosen a filter or check the starting entity.</div>
          : <ResultTable result={result} onPage={onPage} onOpen={onOpenEntity} />)}
        {active === "chart" && <ChartTab result={result} />}
        {active === "compare" && <CompareTab cmp={result.comparison} />}
        {active === "calc" && (
          <div className="stack">
            <div className="notice info">Overall totals count each distinct record once, even when it appears in several groups.</div>
            {result.calculations.map((c) => (
              <div key={c.name} className="node">
                <div className="row between"><b>{c.label}</b><StatusBadge status={c.status} /></div>
                <div className="small" style={{ margin: "4px 0 8px" }}>{c.scope}</div>
                <SupportingTable items={c.supporting} unit={c.unit} onOpen={onOpenEntity} />
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
