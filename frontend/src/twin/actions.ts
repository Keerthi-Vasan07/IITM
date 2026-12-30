import { api } from "../api.js";
import { useTwin } from "./store";
import { focusMachine, focusRack, goOverview, stopCamera } from "./camera";

const S = () => useTwin.getState();

export async function selectMachine(id: string, opts: { fly?: boolean; keepEntity?: boolean } = {}) {
  const { fly = true, keepEntity = false } = opts;
  const m = S().machineById(id);
  const patch: any = { machineId: id };
  if (!keepEntity) patch.entity = null;
  if (!m) {                                    // exists in the inventory but not in the scene payload
    useTwin.setState({ ...patch, highlight: { machineIds: [], pduIds: [], rackIds: [], source: "machine" } });
    S().say("This machine has no 3D representation.", true);
    return;
  }
  useTwin.setState({ ...patch, highlight: { machineIds: [id], pduIds: m.pdu_ids, rackIds: m.rac_id ? [m.rac_id] : [], source: "machine" } });
  if (!m.placed) {
    S().say(`${m.number} cannot be shown in 3D: ${m.not_drawn_reason}. Its details are still available.`, true);
    return;
  }
  if (fly) await focusMachine(id);
  else useTwin.setState({ inspectRack: m.rac_id });
}

export async function openRack(id: string) {
  const r = S().rackById(id);
  if (!r) return;
  useTwin.setState({ inspectRack: id, machineId: null });
  await focusRack(id, 1.5);
}

/** Search / cross-navigation entry point: any entity ID (machine, person, RAC, PDU, UPS, ..., dept:X). */
export async function focusEntity(id: string) {
  if (S().machineById(id)) return selectMachine(id);
  try {
    const res = await api.entityMachines(id);
    const h = res.highlight;
    useTwin.setState({ entity: res, machineId: null, highlight: { machineIds: h.machine_ids, pduIds: h.pdu_ids, rackIds: h.rac_ids, source: res.entity.type } });
    const type = res.entity.type;
    if (type === "RAC") { await openRack(id); useTwin.setState({ machineId: null }); }
    else if (type === "PDU") {
      const pdu = S().pduById(id);
      if (pdu?.rac_id) {
        useTwin.setState({ inspectRack: pdu.rac_id });
        const rack = S().rackById(pdu.rac_id), idx = rack ? rack.pdu_ids.indexOf(id) : 0;
        await focusRack(pdu.rac_id, 1.8, idx % 2 === 0 ? -140 : 140);      // look at the strip from its own side, rear three-quarter
      }
    } else if (h.rac_ids.length === 1) { useTwin.setState({ inspectRack: h.rac_ids[0] }); await focusRack(h.rac_ids[0], 1.5); }
    else await goOverview();
  } catch (e: any) { S().say(e.message || "Could not open this record", true); }
}

/** Look at the open rack from behind (PDUs and cables are at the rear). */
export function rearView() {
  const id = S().inspectRack;
  if (id) return focusRack(id, 1.6, 150);
}

export function goHome() {
  stopCamera();
  useTwin.setState({ inspectRack: null, machineId: null, entity: null, highlight: { machineIds: [], pduIds: [], rackIds: [], source: null } });
  return goOverview(1.5);
}
