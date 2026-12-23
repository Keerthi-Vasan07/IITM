const j = async (m: string, u: string, b?: any) => {
  const r = await fetch('/api' + u, { method: m, headers: { 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined })
  const d = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail || r.statusText))
  return d
}
export const api = { get: (u: string) => j('GET', u), post: (u: string, b?: any) => j('POST', u, b || {}), put: (u: string, b: any) => j('PUT', u, b), del: (u: string) => j('DELETE', u) }
export const ROOM_W = 20, ROOM_D = 15, GRID = 0.6, UH = 0.04445, BASE = 0.07
