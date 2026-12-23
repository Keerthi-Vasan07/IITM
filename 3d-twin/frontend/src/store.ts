import { create } from 'zustand'
import { api } from './api'
type AnyRow = Record<string, any>
type S = AnyRow
const edgeTargets = (edges: AnyRow[], source: string, relation: string) => edges.filter(e => e.source === source && e.relation === relation).map(e => e.target)
const edgeSources = (edges: AnyRow[], target: string, relation: string) => edges.filter(e => e.target === target && e.relation === relation).map(e => e.source)
const posNumber = (p: string) => { const m = /^P(\d+)$/i.exec(String(p || '')); return m ? Number(m[1]) : null }
function makePlacements(machines: AnyRow[], edges: AnyRow[]) {
  const out: AnyRow[] = []
  for (const machine of machines) {
    const rackId = edgeTargets(edges, machine.id, 'INSTALLED_IN')[0]
    const positions = (machine.positions || []).map(posNumber).filter((n: number | null): n is number => n !== null).sort((a: number, b: number) => a - b)
    if (!rackId || !positions.length) continue
    const contiguous = positions.every((n: number, i: number) => i === 0 || n === positions[i - 1] + 1)
    if (!contiguous) continue
    out.push({ id: machine.id, machine_id: machine.id, rack_id: rackId, u_position: positions[0],
      u_size: positions.length, visual_size: positions.length, recorded_u_size: machine.u_size ?? null,
      position_labels: (machine.positions || []).slice(), machine_number: machine.machine_number })
  }
  return out
}
export const useStore = create<S>((set, get) => ({
  zones: [], racks: [], machines: [], persons: [], pdus: [], placements: [], edges: [], snapshot: null,
  stats: null, mode: 'explore', tab: 'racks', page: 'twin', inspect: null, cameraRackId: null, selPl: null,
  selectedMachine: null, selectedEntity: null, searchResults: [], searchQuery: '',
  carry: null, cursor: null, ghostU: null, toast: null, loading: true, highlight: null,
  say: (t: string, err = false) => { set({ toast: { t, err } }); setTimeout(() => set({ toast: null }), 3500) },
  load: async () => {
    try {
      const [zones, racksRaw, snapshot] = await Promise.all([api.get('/zones'), api.get('/racks'), api.snapshot()])
      const records = snapshot.records || {}
      const racks = (racksRaw || []).filter((r: AnyRow) => !r.demo)
      const machines = records.MACHINE || [], persons = records.PERSON || [], pdus = records.PDU || [], edges = snapshot.edges || []
      const placements = makePlacements(machines, edges)
      set({ zones, racks, machines, persons, pdus, placements, edges, snapshot, stats: null, loading: false })
      const activeQuery = get().searchQuery
      if (activeQuery) get().search(activeQuery)
    } catch (e: any) { set({ loading: false }); get().say('Could not load the infrastructure source: ' + e.message, true) }
  },
  search: async (q: string) => {
    set({ searchQuery: q })
    if (!q.trim()) return set({ searchResults: [] })
    try { const r = await api.searchInfra(q); set({ searchResults: r.matches || [] }) }
    catch (e: any) { get().say('Search failed: ' + e.message, true) }
  },
  associatedMachines: (entityId: string, entityType: string) => {
    const { machines, edges } = get()
    if (entityType === 'MACHINE') return machines.filter((m: AnyRow) => m.id === entityId)
    // Walk recorded edges in both directions. This lets UPS/MCB/DB/Socket and
    // Power searches expose downstream machines without inventing relationships.
    const seen = new Set<string>([entityId]), queue: Array<{ id: string; depth: number }> = [{ id: entityId, depth: 0 }], found = new Set<string>()
    while (queue.length) {
      const current = queue.shift()!
      if (current.depth >= 6) continue
      for (const edge of edges) {
        let next: string | null = null
        if (edge.source === current.id) next = edge.target
        else if (edge.target === current.id) next = edge.source
        if (!next || seen.has(next)) continue
        seen.add(next)
        if (machines.some((m: AnyRow) => m.id === next)) found.add(next)
        else queue.push({ id: next, depth: current.depth + 1 })
      }
    }
    return [...found].map(id => machines.find((m: AnyRow) => m.id === id)).filter(Boolean)
  },
  run: async (fn: () => Promise<any>, ok?: string) => {
    try { await fn(); await get().load(); if (ok) get().say(ok); return true }
    catch (e: any) { get().say(e.message, true); return false }
  },
}))
