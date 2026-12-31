import React, { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { api, setCsrfToken } from "./api.js";
import Analytics from "./components/Analytics.jsx";
import DataManagement from "./components/DataManagement.jsx";
import Explorer from "./components/Explorer.jsx";
import Guided from "./components/Guided.jsx";
import History from "./components/History.jsx";
import Inventory from "./components/Inventory.jsx";
import LoginPage from "./components/LoginPage.jsx";
import Overview from "./components/Overview.jsx";
import QueryBuilder from "./components/QueryBuilder.jsx";
import Quality from "./components/Quality.jsx";
import Settings from "./components/Settings.jsx";
import UserManagement from "./components/UserManagement.jsx";
import { ErrorBox, Loading } from "./components/common.jsx";
import { SchemaCtx } from "./components/schemaUtils.js";
import { onNavigate } from "./nav.js";

const TwinPage = lazy(() => import("./twin/TwinPage.tsx"));

const NAV = [
  ["overview", "Overview", "M3 3h7v7H3zM14 3h7v4h-7zM14 10h7v11h-7zM3 13h7v8H3z"],
  ["twin", "3D Digital Twin", "M12 2l9 5v10l-9 5-9-5V7zM12 12l9-5M12 12v10M12 12L3 7"],
  ["guided", "Ask a question", "M9 9a3 3 0 115 2c-1 1-2 1.5-2 3M12 18v.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"],
  ["inventory", "Inventory", "M4 5h16v4H4zM4 11h16v4H4zM4 17h16v3H4z"],
  ["explorer", "Relationship explorer", "M6 6a2 2 0 100 .01M18 6a2 2 0 100 .01M12 18a2 2 0 100 .01M7.5 7.5L11 16M16.5 7.5L13 16"],
  ["analytics", "Analytics", "M4 20V10M10 20V4M16 20v-8M22 20H2"],
  ["quality", "Data quality", "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM9 12l2 2 4-4"],
  ["builder", "Advanced query", "M4 6h16M4 12h10M4 18h6M17 15l3 3-3 3"],
  ["history", "Saved and history", "M12 8v5l3 2M3 12a9 9 0 109-9 9 9 0 00-6.4 2.6L3 8M3 3v5h5"],
  ["data", "Data management", "M5 3h10l4 4v14H5zM14 3v5h5M8 13h8M8 17h8"],
  ["settings", "Settings", "M12 15a3 3 0 100-6 3 3 0 000 6zM19 12a7 7 0 00-.1-1.2l2-1.5-2-3.4-2.3.9a7 7 0 00-2-1.2L14.2 3h-4l-.4 2.6a7 7 0 00-2 1.2l-2.3-.9-2 3.4 2 1.5A7 7 0 005 12c0 .4 0 .8.1 1.2l-2 1.5 2 3.4 2.3-.9a7 7 0 002 1.2l.4 2.6h4l.4-2.6a7 7 0 002-1.2l2.3.9 2-3.4-2-1.5c.1-.4.1-.8.1-1.2z"],
];

export default function App() {
  const [authChecked, setAuthChecked] = useState(false);
  const [user, setUser] = useState(null);
  const [needsSetup, setNeedsSetup] = useState(false);
  const [view, setView] = useState("overview");
  const [schema, setSchema] = useState(null);
  const [health, setHealth] = useState(null);
  const [error, setError] = useState(null);
  const [request, setRequest] = useState(null);       // spec handed to the advanced query builder
  const [entityId, setEntityId] = useState(null);      // record handed to the explorer
  const [twinFocus, setTwinFocus] = useState(null);    // entity the 3D twin should fly to
  const [twinSeen, setTwinSeen] = useState(false);     // mount the heavy 3D scene on first visit, then keep it alive

  useEffect(() => {
    api.authMe()
      .then((res) => {
        setNeedsSetup(!!res.needs_setup);
        if (res.authenticated && res.user) {
          setCsrfToken(res.csrf_token || "");
          setUser(res.user);
        } else {
          setCsrfToken("");
          setUser(null);
        }
      })
      .catch((e) => setError(e))
      .finally(() => setAuthChecked(true));
  }, []);

  useEffect(() => {
    const onExpired = () => {
      setCsrfToken("");
      setUser(null);
      setSchema(null);
      setHealth(null);
    };
    window.addEventListener("iitm-auth-expired", onExpired);
    return () => window.removeEventListener("iitm-auth-expired", onExpired);
  }, []);

  const load = useCallback(() => {
    if (!user) return;
    Promise.all([api.schema(), api.health()]).then(([s, h]) => { setSchema(s); setHealth(h); setError(null); }, setError);
  }, [user]);
  useEffect(load, [load]);

  const handleLogout = useCallback(async () => {
    try { await api.logout(); } catch { /* ignore */ }
    setCsrfToken("");
    setUser(null);
    setSchema(null);
    setHealth(null);
    setView("overview");
  }, []);

  const go = useCallback((v) => { setView(v); if (v === "twin") setTwinSeen(true); }, []);
  const openQuery = useCallback((spec, run = false, extra = {}) => { setRequest({ spec, run, ts: Date.now(), ...extra }); go("builder"); }, [go]);
  const openEntity = useCallback((id) => { setEntityId(id + "#" + Date.now()); go("explorer"); }, [go]);

  useEffect(() => onNavigate((d) => {
    if (d.view === "twin") { setTwinFocus(d.focus ? { entity: d.focus, ts: d.ts || Date.now() } : null); go("twin"); }
    else if (d.view === "explorer" && d.entity) openEntity(d.entity);
    else go(d.view);
  }), [go, openEntity]);

  if (!authChecked) return <main><Loading what="session" /></main>;
  if (!user) {
    return (
      <LoginPage
        needsSetup={needsSetup}
        onSuccess={(u) => {
          setNeedsSetup(false);
          setError(null);
          setUser(u);
        }}
      />
    );
  }
  if (error) return <main><h1>Cannot reach the server</h1><ErrorBox error={error} /><p className="muted">Start the backend with <code>python run.py</code> and reload.</p></main>;
  if (!schema) return <main><Loading what="schema" /></main>;

  const rawEntity = entityId ? entityId.split("#")[0] : null;
  const contacts = true;
  const ed = (health && health.editing) || {};
  const isAdmin = user.role === "ADMIN";
  const canEdit = user.role === "ADMIN" || user.role === "EDITOR";
  const navItems = isAdmin
    ? [...NAV.slice(0, -1), ["users", "User management", "M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2M9 7a4 4 0 100 8 4 4 0 000-8zM23 21v-2a4 4 0 00-3-3.87M16 3.13a4 4 0 010 7.75"], NAV[NAV.length - 1]]
    : NAV;
  return (
    <SchemaCtx.Provider value={{ schema, contacts, user, canEdit, isAdmin }}>
      <div className="app">
        <nav className="nav" aria-label="Main">
          <div className="brand">
            <div className="brand-mark" aria-hidden><svg width="18" height="18" viewBox="0 0 32 32"><path d="M8 22V10h4v12zm6 0V14h4v8zm6 0V8h4v14z" fill="#fff" /></svg></div>
            <div><b>IITM Infrastructure</b><span>Intelligence</span></div>
          </div>
          {navItems.map(([k, label, d]) => (
            <button key={k} className="item" aria-current={view === k ? "page" : undefined} onClick={() => go(k)}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={d} /></svg>{label}
            </button>
          ))}
          <div className="spacer" />
          <div className="access small">
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
              <b style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{user.username}</b>
              <span className={`badge ${isAdmin ? "blue" : canEdit ? "amber" : "grey"}`}>{user.role}</span>
            </div>
            <div style={{ marginTop: 4 }}><b>Editing</b> <span className={`badge ${ed.authorised && canEdit ? "blue" : "grey"}`}>{ed.authorised && canEdit ? "On" : "Read-only"}</span></div>
            <div className="faint" style={{ marginTop: 4 }}>DB: SQLite · {health && health.data_version}</div>
            <button className="btn sm" style={{ width: "100%", marginTop: 8 }} onClick={handleLogout}>Sign out</button>
          </div>
        </nav>
        <main className={view === "twin" ? "twin-main" : ""}>
          {view === "overview" && <Overview onQuery={openQuery} />}
          {twinSeen && <div style={{ display: view === "twin" ? "block" : "none", height: "100%" }}>
            <Suspense fallback={<Loading what="3D engine" />}><TwinPage active={view === "twin"} focus={twinFocus} /></Suspense></div>}
          {view === "guided" && <Guided onQuery={openQuery} onOpenEntity={openEntity} />}
          {view === "inventory" && <Inventory />}
          <div style={{ display: view === "builder" ? "block" : "none" }}><QueryBuilder request={request} onOpenEntity={openEntity} /></div>
          {view === "explorer" && <Explorer key={entityId || "x"} initialId={rawEntity} onQuery={openQuery} />}
          {view === "analytics" && <Analytics onQuery={openQuery} />}
          {view === "quality" && <Quality onOpenEntity={openEntity} />}
          {view === "history" && <History onQuery={openQuery} />}
          {view === "data" && <DataManagement />}
          {view === "users" && isAdmin && <UserManagement currentUser={user} />}
          {view === "settings" && <Settings health={health} onApply={load} />}
        </main>
      </div>
    </SchemaCtx.Provider>
  );
}
