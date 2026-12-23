import React, { useCallback, useEffect, useState } from "react";
import { api, getToken, setToken } from "./api.js";
import Analytics from "./components/Analytics.jsx";
import Explorer from "./components/Explorer.jsx";
import History from "./components/History.jsx";
import Overview from "./components/Overview.jsx";
import QueryBuilder from "./components/QueryBuilder.jsx";
import Quality from "./components/Quality.jsx";
import { ErrorBox, Loading } from "./components/common.jsx";
import { SchemaCtx } from "./components/schemaUtils.js";

const NAV = [
  ["overview", "Overview", "M3 3h7v7H3zM14 3h7v4h-7zM14 10h7v11h-7zM3 13h7v8H3z"],
  ["builder", "Query builder", "M4 6h16M4 12h10M4 18h6M17 15l3 3-3 3"],
  ["explorer", "Relationship explorer", "M6 6a2 2 0 100 .01M18 6a2 2 0 100 .01M12 18a2 2 0 100 .01M7.5 7.5L11 16M16.5 7.5L13 16"],
  ["analytics", "Analytics", "M4 20V10M10 20V4M16 20v-8M22 20H2"],
  ["quality", "Data quality", "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM9 12l2 2 4-4"],
  ["history", "Saved and history", "M12 8v5l3 2M3 12a9 9 0 109-9 9 9 0 00-6.4 2.6L3 8M3 3v5h5"],
];

export default function App() {
  const initialEntity = new URLSearchParams(window.location.search).get("entity");
  const [view, setView] = useState(initialEntity ? "explorer" : "overview");
  const [schema, setSchema] = useState(null);
  const [health, setHealth] = useState(null);
  const [error, setError] = useState(null);
  const [request, setRequest] = useState(null);       // spec handed to the query builder
  const [entityId, setEntityId] = useState(initialEntity || null);      // record handed to the explorer
  const [token, setTokenState] = useState(getToken());

  const load = useCallback(() => {
    Promise.all([api.schema(), api.health()]).then(([s, h]) => { setSchema(s); setHealth(h); setError(null); }, setError);
  }, []);
  useEffect(load, [load]);

  const openQuery = useCallback((spec, run = false, extra = {}) => {
    setRequest({ spec, run, ts: Date.now(), ...extra });
    setView("builder");
  }, []);
  const openEntity = useCallback((id) => { setEntityId(id + "#" + Date.now()); setView("explorer"); }, []);

  const applyToken = () => { setToken(token.trim()); load(); };

  if (error) return <main><h1>Cannot reach the server</h1><ErrorBox error={error} /><p className="muted">Start the backend with <code>python run.py</code> and reload.</p></main>;
  if (!schema) return <main><Loading what="schema" /></main>;

  const rawEntity = entityId ? entityId.split("#")[0] : null;
  return (
    <SchemaCtx.Provider value={{ schema, contacts: !!(health && health.contacts_visible) }}>
      <div className="app">
        <nav className="nav" aria-label="Main">
          <div className="brand">
            <div className="brand-mark" aria-hidden><svg width="18" height="18" viewBox="0 0 32 32"><path d="M8 22V10h4v12zm6 0V14h4v8zm6 0V8h4v14z" fill="#fff" /></svg></div>
            <div><b>IITM Infrastructure</b><span>Intelligence</span></div>
          </div>
          {NAV.map(([k, label, d]) => (
            <button key={k} className="item" aria-current={view === k ? "page" : undefined} onClick={() => setView(k)}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={d} /></svg>{label}
            </button>
          ))}
          <div className="spacer" />
          <div className="access">
            <div className="small"><b>Contact details</b> <span className={`badge ${health && health.contacts_visible ? "blue" : "grey"}`}>{health && health.contacts_visible ? "Visible" : "Hidden"}</span></div>
            <input type="password" aria-label="Access token" placeholder="Access token" value={token} onChange={(e) => setTokenState(e.target.value)} onKeyDown={(e) => e.key === "Enter" && applyToken()} autoComplete="off" />
            <button className="btn sm" style={{ marginTop: 6 }} onClick={applyToken}>Apply token</button>
            <div className="small faint" style={{ marginTop: 6 }}>Data version {health && health.data_version}</div>
          </div>
        </nav>
        <main>
          {view === "overview" && <Overview onQuery={openQuery} />}
          <div style={{ display: view === "builder" ? "block" : "none" }}><QueryBuilder request={request} onOpenEntity={openEntity} /></div>
          {view === "explorer" && <Explorer key={entityId || "x"} initialId={rawEntity} onQuery={openQuery} />}
          {view === "analytics" && <Analytics onQuery={openQuery} />}
          {view === "quality" && <Quality onOpenEntity={openEntity} />}
          {view === "history" && <History onQuery={openQuery} />}
        </main>
      </div>
    </SchemaCtx.Provider>
  );
}
