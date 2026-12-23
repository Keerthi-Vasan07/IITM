// Thin API client. The UI never computes infrastructure metrics - it only renders API results.
const TOKEN_KEY = "iitm_access_token";
export const getToken = () => sessionStorage.getItem(TOKEN_KEY) || "";
export const setToken = (t) => (t ? sessionStorage.setItem(TOKEN_KEY, t) : sessionStorage.removeItem(TOKEN_KEY));

const API_PREFIX = import.meta.env.VITE_API_PREFIX || (window.location.pathname.startsWith("/management") ? "/management" : "");

async function call(method, url, body) {
  const target = url.startsWith("/api/") ? API_PREFIX + url : url;
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const t = getToken();
  if (t) headers["X-Access-Token"] = t;
  const res = await fetch(target, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON error */ }
  if (!res.ok) {
    const err = new Error((data && (data.message || (data.issues && data.issues[0] && data.issues[0].message))) || `HTTP ${res.status}`);
    err.status = res.status; err.payload = data; throw err;
  }
  return data;
}
const q = (o) => "?" + new URLSearchParams(Object.entries(o).filter(([, v]) => v !== undefined && v !== "")).toString();

export const api = {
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
};
