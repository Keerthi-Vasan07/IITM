// One shared Server-Sent-Events connection. Every screen subscribes; nothing reloads the whole page.
const subs = new Set();
let es = null;
let last = { revision: null, data_version: null };

function connect() {
  if (es || typeof EventSource === "undefined") return;
  es = new EventSource("/api/events");
  es.onmessage = (m) => {
    let ev; try { ev = JSON.parse(m.data); } catch { return; }
    if (ev.kind === "hello") { last = { revision: ev.revision, data_version: ev.data_version }; }
    if (ev.revision) last.revision = ev.revision;
    if (ev.data_version) last.data_version = ev.data_version;
    subs.forEach((fn) => { try { fn(ev); } catch { /* a subscriber must not break the others */ } });
  };
  es.onerror = () => { /* EventSource reconnects by itself (retry: 3000) */ };
}

/** Subscribe to server events (data_changed, layout_changed, sync_started, sync_error). Returns an unsubscribe fn. */
export function onServerEvent(fn) {
  subs.add(fn);
  connect();
  return () => { subs.delete(fn); if (!subs.size && es) { es.close(); es = null; } };
}
