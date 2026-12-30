import { create } from 'zustand'
import { api } from './api'
type S = any
export const useStore = create<S>((set, get) => ({
  zones: [], racks: [], equipment: [], machines: [], placements: [], stats: null, persons: [],
  mode: 'explore', tab: 'racks', inspect: null, selPl: null, carry: null, cursor: null, ghostU: null, toast: null, loading: true, highlight: null,
  say: (t: string, err = false) => { set({ toast: { t, err } }); setTimeout(() => set({ toast: null }), 3500) },
  load: async () => {
    try {
      const [zones, racks, equipment, machines, placements, stats, persons] = await Promise.all(['zones', 'racks', 'equipment', 'machines', 'rack-placements', 'dashboard/stats', 'persons'].map(k => api.get(k === 'dashboard/stats' ? '/dashboard/stats' : '/' + k)))
      set({ zones, racks, equipment, machines, placements, stats, persons, loading: false })
    } catch (e: any) { set({ loading: false }); get().say('Backend unreachable: ' + e.message, true) }
  },
  run: async (fn: () => Promise<any>, ok?: string) => {
    try { await fn(); await get().load(); ok && get().say(ok); return true } catch (e: any) { get().say(e.message, true); return false }
  },
}))
