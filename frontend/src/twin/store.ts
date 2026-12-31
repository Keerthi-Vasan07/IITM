import { create } from "zustand";
import { api } from "../api.js";
import { Placement } from "./geometry";

export type Highlight = { machineIds: string[]; pduIds: string[]; rackIds: string[]; source: string | null };
const EMPTY: Highlight = { machineIds: [], pduIds: [], rackIds: [], source: null };

type S = any;
export const useTwin = create<S>((set, get) => ({
  scene: null, loading: true, error: null,
  mode: "explore" as "explore" | "build",
  inspectRack: null as string | null,       // rack whose door is open
  machineId: null as string | null,         // selected machine (opens the information panel)
  hoverId: null as string | null,
  highlight: EMPTY,
  entity: null as any,                      // result of "associated machines" for the searched entity
  showCables: true,
  carry: null as null | { id: string; rotation: number },
  cursor: null as null | [number, number],
  toast: null as null | { t: string; err: boolean },
  busy: false,
  manage: false,
  zoneEditor: false,
  drawing: false,
  drawPoints: [] as [number, number][],
  selectedZoneId: null as string | null,
  navMode: "orbit" as "orbit" | "pan",
  saveState: "idle" as "idle" | "saving" | "saved" | "failed",
  saveError: null as string | null,
  camBusy: false,                           // true while the camera is travelling

  setSaveState: (saveState: "idle" | "saving" | "saved" | "failed", saveError: string | null = null) => {
    set({ saveState, saveError });
    if (saveState === "saved") {
      setTimeout(() => { if (get().saveState === "saved") set({ saveState: "idle" }); }, 3000);
    }
  },

  say: (t: string, err = false) => { set({ toast: { t, err } }); setTimeout(() => get().toast?.t === t && set({ toast: null }), err ? 6000 : 3500); },

  load: async () => {
    try {
      const scene = await api.scene();
      set({ scene, loading: false, error: null });
    } catch (e: any) { set({ loading: false, error: e.message || String(e) }); }
  },
  /** Re-read the central data after an edit; keeps selection, re-runs the active entity view. */
  refresh: async () => {
    await get().load();
    const ent = get().entity?.entity?.id;
    if (ent) { try { set({ entity: await api.entityMachines(ent) }); } catch { set({ entity: null }); } }
  },

  placements: (): Record<string, Placement & { placed: boolean }> => {
    const out: any = {};
    for (const r of get().scene?.racks || []) out[r.id] = { x: r.layout.x, z: r.layout.z, rotation: r.layout.rotation, placed: r.layout.placed };
    return out;
  },
  machineById: (id: string) => get().scene?.machines.find((m: any) => m.id === id),
  pduById: (id: string) => get().scene?.pdus.find((p: any) => p.id === id),
  rackById: (id: string) => get().scene?.racks.find((r: any) => r.id === id),

  setHighlight: (h: Partial<Highlight> | null) => set({ highlight: h ? { ...EMPTY, ...h } : EMPTY }),
  clearSelection: () => set({ machineId: null, highlight: EMPTY, entity: null }),
}));
