// Tiny navigation bus so 3D and management screens can open each other by real entity ID.
const bus = new EventTarget();
export const navigate = (view, payload = {}) => bus.dispatchEvent(new CustomEvent("nav", { detail: { view, ...payload } }));
export const onNavigate = (fn) => {
  const h = (e) => fn(e.detail);
  bus.addEventListener("nav", h);
  return () => bus.removeEventListener("nav", h);
};
/** Ask the 3D twin to focus an entity (machine, RAC, PDU, person, department, ...). */
export const viewIn3D = (entityId) => navigate("twin", { focus: entityId, ts: Date.now() });
/** Ask the management UI to open the relationship explorer on an entity. */
export const openRecord = (entityId) => navigate("explorer", { entity: entityId });
