const json = async (method: string, url: string, body?: any) => {
  const headers: Record<string, string> = { Accept: 'application/json', 'Content-Type': 'application/json' }
  const accessToken = sessionStorage.getItem('iitm_access_token') || ''
  const editToken = sessionStorage.getItem('iitm_edit_token') || ''
  if (accessToken) headers['X-Access-Token'] = accessToken
  if (editToken) headers['X-Edit-Token'] = editToken
  const response = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.message || data.detail || response.statusText)
  return data
}
export const api = {
  get: (url: string) => json('GET', '/api' + url),
  post: (url: string, body?: any) => json('POST', '/api' + url, body || {}),
  put: (url: string, body: any) => json('PUT', '/api' + url, body),
  del: (url: string) => json('DELETE', '/api' + url),
  snapshot: () => json('GET', '/management/api/3d/snapshot'),
  searchInfra: (q: string) => json('GET', '/management/api/search?q=' + encodeURIComponent(q)),
  updateMachine: (id: string, body: any) => json('PATCH', '/management/api/3d/machines/' + encodeURIComponent(id), body),
  presets: () => json('GET', '/management/api/presets'),
  executeQuery: (spec: any) => json('POST', '/management/api/query/execute', { spec, page: { offset: 0, size: 100 } }),
  overview: () => json('GET', '/management/api/overview'),
}
export const ROOM_W = 20, ROOM_D = 15, GRID = 0.6, UH = 0.04445, BASE = 0.07
