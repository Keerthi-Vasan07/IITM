// Thin API client. The UI never computes infrastructure metrics - it only renders API results.
const EDIT_KEY = "iitm_edit_token";
const store = () => { try { return window.sessionStorage; } catch { return null; } };
export const getEditToken = () => (store() && store().getItem(EDIT_KEY)) || "";
export const setEditToken = (t) => store() && (t ? store().setItem(EDIT_KEY, t) : store().removeItem(EDIT_KEY));

let _csrfToken = "";
export const setCsrfToken = (t) => { _csrfToken = t || ""; };
export const getCsrfToken = () => _csrfToken;

async function call(method, url, body) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const et = getEditToken();
  if (et) headers["X-Edit-Token"] = et;
  if (_csrfToken && method !== "GET" && method !== "HEAD") headers["X-CSRF-Token"] = _csrfToken;
  const res = await fetch(url, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON error */ }
  if (!res.ok) {
    if (res.status === 401 && url !== "/api/auth/login" && url !== "/api/auth/me") {
      try { window.dispatchEvent(new CustomEvent("iitm-auth-expired")); } catch { /* ignore */ }
    }
    const err = new Error((data && (data.message || data.error || (data.issues && data.issues[0] && data.issues[0].message))) || `HTTP ${res.status}`);
    err.status = res.status; err.payload = data; err.code = data && data.code; throw err;
  }
  return data;
}
const q = (o) => "?" + new URLSearchParams(Object.entries(o).filter(([, v]) => v !== undefined && v !== "")).toString();

export const api = {
  // ---- authentication & admin user management
  authMe: () => call("GET", "/api/auth/me"),
  login: (username, password) => call("POST", "/api/auth/login", { username, password }),
  logout: () => call("POST", "/api/auth/logout", {}),
  adminUsers: () => call("GET", "/api/admin/users"),
  createUser: (body) => call("POST", "/api/admin/users", body),
  updateUser: (id, body) => call("PUT", `/api/admin/users/${encodeURIComponent(id)}`, body),
  resetUserPassword: (id, body) => call("POST", `/api/admin/users/${encodeURIComponent(id)}/reset-password`, body),
  deleteUser: (id) => call("DELETE", `/api/admin/users/${encodeURIComponent(id)}`),
  health: () => call("GET", "/api/health"),
  schema: () => call("GET", "/api/schema"),
  values: (entity, field) => call("GET", "/api/schema/values" + q({ entity, field, limit: 100 })),
  paths: (from, to) => call("GET", "/api/schema/paths" + q({ from, to })),
  validate: (spec) => call("POST", "/api/query/validate", { spec }),
  execute: (spec, page, extra = {}) => call("POST", "/api/query/execute", { spec, page, ...extra }),
  resolve: (text, entity) => call("GET", "/api/resolve" + q({ q: text, entity })),
  presets: () => call("GET", "/api/presets"),
  search: (text) => call("GET", "/api/search" + q({ q: text })),
  entity: (id) => call("GET", `/api/entity/${encodeURIComponent(id)}`),
  tree: (id, direction, depth = 1) => call("GET", `/api/entity/${encodeURIComponent(id)}/tree` + q({ direction, depth })),
  paths_of: (id, direction) => call("GET", `/api/entity/${encodeURIComponent(id)}/paths` + q({ direction })),
  overview: () => call("GET", "/api/overview"),
  analytics: () => call("GET", "/api/analytics"),
  quality: () => call("GET", "/api/quality"),
  saved: () => call("GET", "/api/saved"),
  save: (name, spec, description, id) =>
    id ? call("PUT", `/api/saved/${id}`, { name, spec, description }) : call("POST", "/api/saved", { name, spec, description }),
  deleteSaved: (id) => call("DELETE", `/api/saved/${id}`),
  history: () => call("GET", "/api/history"),
  clearHistory: () => call("DELETE", "/api/history"),
  // ---- 3D twin / editing / guided / data management
  entities: (type) => call("GET", "/api/entities" + q({ type })),
  scene: () => call("GET", "/api/twin/scene"),
  layout: () => call("GET", "/api/twin/layout"),
  saveLayout: (racks) => call("PUT", "/api/twin/layout", { racks }),
  racPlacements: () => call("GET", "/api/rac-placements"),
  racPlacement: (id) => call("GET", `/api/rac-placements/${encodeURIComponent(id)}`),
  saveRacPlacement: (id, body) => call("PUT", `/api/rac-placements/${encodeURIComponent(id)}`, body),
  validateRacPlacement: (id, body) => call("POST", `/api/rac-placements/${encodeURIComponent(id)}/validate`, body),
  twinSearch: (text, limit = 30) => call("GET", "/api/twin/search" + q({ q: text, limit })),
  entityMachines: (id) => call("GET", `/api/twin/entity/${encodeURIComponent(id)}/machines`),
  machineDetail: (id) => call("GET", `/api/twin/machine/${encodeURIComponent(id)}`),
  saveMachine: (id, body) => call("PUT", `/api/twin/machine/${encodeURIComponent(id)}`, body),
  guidedCatalog: () => call("GET", "/api/guided/catalog"),
  guidedRun: (entity, operation, params, page) => call("POST", "/api/guided/run", { entity, operation, params, page }),
  dataInfo: () => call("GET", "/api/data/info"),
  regenerate: () => call("POST", "/api/data/regenerate", {}),
  restore: (backup_id) => call("POST", "/api/data/restore", { backup_id }),
  // ---- browser workbook editor / sync / racs
  workbook: () => call("GET", "/api/workbook"),
  sheet: (name) => call("GET", `/api/workbook/sheet/${encodeURIComponent(name)}`),
  saveWorkbook: (body) => call("POST", "/api/workbook/save", body),
  createSheet: (name, total_u, base_revision, zone_id) => call("POST", "/api/workbook/sheets", { name, total_u, base_revision, zone_id }),
  reorderSheets: (order) => call("PUT", "/api/workbook/sheets/order", { order }),
  renameSheet: (name, new_name, base_revision) => call("PUT", `/api/workbook/sheets/${encodeURIComponent(name)}`, { new_name, base_revision }),
  deleteSheet: (name) => call("DELETE", `/api/workbook/sheets/${encodeURIComponent(name)}?confirm=1`),
  archives: () => call("GET", "/api/workbook/archives"),
  restoreArchive: (id) => call("POST", `/api/workbook/archives/${encodeURIComponent(id)}/restore`, {}),
  syncStatus: () => call("GET", "/api/sync/status"),
  syncCheck: () => call("POST", "/api/sync/check", {}),
  audit: (params = {}) => call("GET", "/api/audit" + q(params)),
  metadata: () => call("GET", "/api/metadata"),
  saveOverrides: (overrides) => call("PUT", "/api/metadata/overrides", overrides),
  // racs / machines / floor / export
  racs: () => call("GET", "/api/racs"),
  createRac: (body) => call("POST", "/api/racs", body),
  updateRac: (id, body) => call("PATCH", `/api/racs/${encodeURIComponent(id)}`, body),
  deleteRac: (id) => call("DELETE", `/api/racs/${encodeURIComponent(id)}?confirm=1`),
  createMachine: (body) => call("POST", "/api/machines", body),
  deleteMachine: (id) => call("DELETE", `/api/machines/${encodeURIComponent(id)}?confirm=1`),
  moveMachine: (id, body) => call("POST", `/api/machines/${encodeURIComponent(id)}/move`, body),
  floor: () => call("GET", "/api/twin/floor"),
  saveFloor: (floor) => call("PUT", "/api/twin/floor", floor),
  // ---- independent DB & floor zones
  dbInfo: () => call("GET", "/api/db/info"),
  dbBackup: () => call("POST", "/api/db/backup", {}),
  walls: () => call("GET", "/api/twin/walls"),
  saveWalls: (walls) => call("PUT", "/api/twin/walls", { walls }),
  zones: () => call("GET", "/api/twin/zones"),
  createZone: (zone) => call("POST", "/api/twin/zones", zone),
  updateZone: (id, patch) => call("PATCH", `/api/twin/zones/${encodeURIComponent(id)}`, patch),
  deleteZone: (id, reassign_to) => call("DELETE", `/api/twin/zones/${encodeURIComponent(id)}` + q({ confirm: "1", reassign_to: reassign_to || undefined })),
  assignRacToZone: (zid, rac_id, assigned) => call("POST", `/api/twin/zones/${encodeURIComponent(zid)}/assign-rac`, { rac_id, assigned }),
};

/** POST a JSON body and save the binary response (reports) as a file. Resolves to the filename. */
export async function downloadReport(url, body) {
  const headers = { "Content-Type": "application/json" };
  const et = getEditToken(); if (et) headers["X-Edit-Token"] = et;
  if (_csrfToken) headers["X-CSRF-Token"] = _csrfToken;
  const res = await fetch(url, { method: "POST", headers, credentials: "same-origin", body: JSON.stringify(body) });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try { const d = await res.json(); msg = d.message || (d.issues && d.issues[0] && d.issues[0].message) || msg; } catch { /* not JSON */ }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)/i.exec(cd);
  const name = m ? decodeURIComponent(m[1]) : "report";
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  return name;
}
