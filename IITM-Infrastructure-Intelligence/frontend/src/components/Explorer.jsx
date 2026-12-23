import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { Chain, ErrorBox, Loading, Tabs, fmt } from "./common.jsx";
import { useSchema } from "./schemaUtils.js";

function TreeNode({ node, direction, ancestors, onSelect, selected, defaultOpen }) {
  const [open, setOpen] = useState(!!defaultOpen);
  const [kids, setKids] = useState(node.children || null);
  const [busy, setBusy] = useState(false);
  const expandable = true;
  const toggle = async () => {
    if (!open && kids === null) {
      setBusy(true);
      try { const t = await api.tree(node.ref.id, direction, 1); setKids(t.children); } catch { setKids([]); }
      setBusy(false);
    }
    setOpen(!open);
  };
  useEffect(() => { if (defaultOpen && kids === null) toggle(); /* eslint-disable-next-line */ }, []);
  const chain = [...ancestors, node.ref.id];
  const visible = (kids || []).filter((k) => !ancestors.includes(k.ref.id) && k.ref.id !== node.ref.id);
  return (
    <li>
      {expandable && <button className="toggle" aria-label={open ? "Collapse" : "Expand"} aria-expanded={open} onClick={toggle}>{busy ? "…" : open ? "−" : "+"}</button>}
      {node.relation && <span className="rel">{node.direction === "forward" ? node.relation.toLowerCase().replace(/_/g, " ") : `${node.relation.toLowerCase().replace(/_/g, " ")} (incoming)`}</span>}
      <button className="link" style={selected === node.ref.id ? { fontWeight: 600 } : undefined} onClick={() => onSelect(node.ref.id)}>{node.ref.display}</button>
      <span className="faint small"> {node.ref.type}</span>
      {open && (visible.length ? <ul>{visible.map((k) => <TreeNode key={`${k.relation}${k.direction}${k.ref.id}`} node={k} direction={direction} ancestors={chain} onSelect={onSelect} selected={selected} />)}</ul>
        : <ul><li className="faint small">{kids === null ? "" : "No further relationships."}</li></ul>)}
    </li>
  );
}

function Details({ d }) {
  const comp = Object.entries(d.computed).filter(([, c]) => c.value !== null && c.value !== undefined && c.label !== "Display name");
  const fields = Object.entries(d.record);
  return (
    <div className="stack">
      <div className="row between"><h2 style={{ margin: 0 }}>{d.ref.display}</h2><span className="badge blue">{d.ref.type}</span></div>
      <div className="small muted">{d.ref.id} · {d.degree.out} outgoing, {d.degree.in} incoming relationships</div>
      <dl className="kv">
        {fields.map(([k, v]) => {
          const meta = d.fields[k] || {};
          return <React.Fragment key={k}><dt>{meta.label || k}</dt><dd>{v === "[restricted]" ? <span className="badge grey">Restricted</span> : fmt(v)}{meta.unit && v !== null && v !== "" ? <span className="unit">{meta.unit}</span> : null}</dd></React.Fragment>;
        })}
      </dl>
      {comp.length > 0 && <><h3 style={{ marginTop: 8 }}>Calculated from related records</h3>
        <dl className="kv">{comp.map(([k, c]) => <React.Fragment key={k}><dt>{c.label}</dt><dd>{fmt(c.value)}{c.unit && typeof c.value === "number" ? <span className="unit">{c.unit}</span> : null}</dd></React.Fragment>)}</dl></>}
    </div>
  );
}

function Paths({ id, onSelect }) {
  const [dir, setDir] = useState("upstream");
  const [state, setState] = useState({ loading: true });
  useEffect(() => { setState({ loading: true }); api.paths_of(id, dir).then((d) => setState({ d }), (e) => setState({ e })); }, [id, dir]);
  return (
    <div className="stack">
      <div className="row">
        <select aria-label="Direction" value={dir} onChange={(e) => setDir(e.target.value)}>
          <option value="upstream">Toward the supply (machine to DB)</option>
          <option value="downstream">Toward the consumers (DB to machines)</option>
        </select>
      </div>
      {state.loading && <Loading what="paths" />}
      {state.e && <ErrorBox error={state.e} />}
      {state.d && (state.d.paths.length === 1 && state.d.paths[0].length === 1
        ? <div className="empty">No electrical connections are recorded in this direction.</div>
        : <>
            <div className="small muted">{state.d.paths.length} distinct path{state.d.paths.length === 1 ? "" : "s"}. {state.d.complete_chain && dir === "upstream" ? "At least one reaches a DB." : ""}{state.d.truncated ? " List truncated." : ""}</div>
            <div className="stack">{state.d.paths.map((p, i) => <div className="node" key={i}><Chain items={p} onOpen={onSelect} /></div>)}</div>
          </>)}
    </div>
  );
}

export default function Explorer({ initialId, onQuery }) {
  const { schema } = useSchema();
  const [q, setQ] = useState("");
  const [results, setResults] = useState(null);
  const [selected, setSelected] = useState(initialId || null);
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("relations");
  const [direction, setDirection] = useState("both");

  useEffect(() => { if (initialId) setSelected(initialId); }, [initialId]);
  useEffect(() => {
    if (!selected) return;
    setError(null);
    api.entity(selected).then(setDetail, setError);
  }, [selected]);
  useEffect(() => {
    const t = setTimeout(() => { if (q.trim().length >= 1) api.search(q).then(setResults, () => setResults(null)); else setResults(null); }, 250);
    return () => clearTimeout(t);
  }, [q]);

  const startQuery = () => onQuery({ version: 1, title: `Related to ${detail.ref.display}`, from: { entity: detail.ref.type, ids: [detail.ref.id] } }, false);

  return (
    <div>
      <div className="page-head"><div><h1>Relationship explorer</h1>
        <div className="muted">Search any record, follow its connections in either direction, and read complete electrical paths.</div></div></div>
      <div className="explorer">
        <div className="card stack">
          <input type="search" aria-label="Search records" placeholder="Search by name, machine number, hostname, IP or ID" value={q} onChange={(e) => setQ(e.target.value)} />
          {results && (
            <div>
              <div className="small muted" style={{ marginBottom: 4 }}>
                {results.status === "none" ? "No matching record." : `${results.total} match${results.total === 1 ? "" : "es"} (${results.match_type})`}
              </div>
              {results.matches.map((m) => (
                <button key={m.id} className="list-btn" aria-current={selected === m.id} onClick={() => { setSelected(m.id); setTab("relations"); }}>
                  <b>{m.display}</b> <span className="faint small">{schema.entities[m.type].label} · {m.id}</span>
                </button>))}
            </div>
          )}
          {!results && <div className="small muted">Type to search all {Object.values(schema.entities).reduce((a, e) => a + e.count, 0)} records. Records with the same name are listed separately and never merged.</div>}
        </div>
        <div>
          {!selected && <div className="card"><div className="empty">Select a record to see its details and relationships.</div></div>}
          {error && <div className="card"><ErrorBox error={error} /></div>}
          {detail && !error && (
            <div className="card stack">
              <Details d={detail} />
              <div className="row"><button className="btn sm" onClick={startQuery}>Start a query from this record</button><button className="btn sm" onClick={() => { window.top.location.href = `/?entity=${encodeURIComponent(detail.ref.id)}`; }}>View in 3D</button></div>
              <Tabs value={tab} onChange={setTab} items={[["relations", "Relationships"], ["paths", "Connectivity paths"]]} />
              {tab === "relations" && (
                <div className="stack">
                  <div className="row">
                    <select aria-label="Direction" value={direction} onChange={(e) => setDirection(e.target.value)}>
                      <option value="both">Outgoing and incoming</option><option value="forward">Outgoing only</option><option value="reverse">Incoming only</option>
                    </select>
                    <span className="small muted">Use + and − to expand or collapse a branch.</span>
                  </div>
                  <div className="tree"><RelationTree key={`${selected}-${direction}`} id={selected} direction={direction} onSelect={(id) => setSelected(id)} selected={selected} /></div>
                </div>
              )}
              {tab === "paths" && <Paths id={selected} onSelect={(id) => setSelected(id)} />}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function RelationTree({ id, direction, onSelect, selected }) {
  const [root, setRoot] = useState(null);
  useEffect(() => { api.tree(id, direction, 1).then(setRoot, () => setRoot(null)); }, [id, direction]);
  if (!root) return <Loading what="relationships" />;
  if (!root.children.length) return <div className="empty">This record has no relationships in that direction.</div>;
  // group top-level children by relation so counts are visible at a glance
  const groups = {};
  root.children.forEach((c) => { const k = `${c.relation}|${c.direction}`; (groups[k] = groups[k] || []).push(c); });
  return (
    <ul>
      {Object.entries(groups).map(([k, items]) => (
        <li key={k}>
          <div className="small" style={{ margin: "6px 0 2px", fontWeight: 600 }}>
            {items[0].direction === "forward" ? "" : "Incoming: "}{items[0].relation.toLowerCase().replace(/_/g, " ")} <span className="badge grey">{items.length}</span>
          </div>
          <ul>{items.map((c) => <TreeNode key={c.ref.id} node={{ ...c, relation: undefined, children: null }} direction={direction} ancestors={[id]} onSelect={onSelect} selected={selected} />)}</ul>
        </li>
      ))}
    </ul>
  );
}
