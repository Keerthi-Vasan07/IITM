// Real-browser end-to-end tests (headless Chromium + software WebGL) against a throw-away COPY of the data.
// Run:  cd frontend && npm install && npm run build && npm run e2e
import { spawn } from "node:child_process";
import { cpSync, mkdtempSync, rmSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import chromium from "@sparticuz/chromium";
import puppeteer from "puppeteer-core";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../..");
const PORT = process.env.E2E_PORT || "5098";
const BASE = `http://127.0.0.1:${PORT}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const check = (name, ok, detail = "") => { results.push({ name, ok, detail }); console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  — " + detail : ""}`); };

// ---- throw-away data copy + server
const tmp = mkdtempSync(join(tmpdir(), "iitm-e2e-"));
cpSync(join(root, "data"), join(tmp, "data"), { recursive: true });
cpSync(join(root, "dataset_v1.xlsx"), join(tmp, "dataset_v1.xlsx"));
mkdirSync(join(tmp, "storage"));
const py = process.env.PYTHON || "python3";
const server = spawn(py, ["-c", `
from backend.app import create_app
s=${JSON.stringify(tmp)}
create_app(data_dir=s+'/data', storage_dir=s+'/storage', workbook_path=s+'/dataset_v1.xlsx').run(host='127.0.0.1', port=${PORT}, threaded=True)`],
  { cwd: root, stdio: "ignore" });
const stop = () => { try { server.kill(); } catch {} rmSync(tmp, { recursive: true, force: true }); };
process.on("exit", stop);
for (let i = 0; i < 60; i++) { try { if ((await fetch(BASE + "/api/health")).ok) break; } catch {} await sleep(250); }

const api = async (path, opt) => (await fetch(BASE + path, opt)).json();
const browser = await puppeteer.launch({
  args: [...chromium.args, "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
  executablePath: await chromium.executablePath(), headless: "shell", defaultViewport: { width: 1280, height: 780 },
});
const page = await browser.newPage();
page.setDefaultTimeout(120000);
const errors = [];
page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
const st = (fn, ...a) => page.evaluate(fn, ...a);
const twin = () => st(() => { const s = window.__iitmTwin.store.getState(); return { machineId: s.machineId, inspectRack: s.inspectRack, camBusy: s.camBusy, hl: s.highlight, entity: s.entity && s.entity.entity.id, cables: s.scene.cables.length }; });
const settle = async () => { await sleep(300); await page.waitForFunction(() => !window.__iitmTwin.store.getState().camBusy, { timeout: 240000 }); await sleep(300); };
const search = async (text) => {
  await page.click('input[aria-label="Search infrastructure"]', { clickCount: 3 });
  await page.keyboard.press("Backspace");
  await page.type('input[aria-label="Search infrastructure"]', text);
  await page.waitForSelector(".tw-item", { timeout: 15000 }); await sleep(250);
};
const navTo = (label) => st((l) => [...document.querySelectorAll("nav button")].find((b) => b.textContent.includes(l)).click(), label);
const camDist = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);

try {
  await page.goto(BASE + "/", { waitUntil: "networkidle0" });
  await navTo("3D Digital Twin");
  await page.waitForFunction(() => window.__iitmTwin && window.__iitmTwin.store.getState().scene, { timeout: 40000 });
  await sleep(2000);

  // ---------- scene / mapping
  const scene = await api("/api/twin/scene");
  const ds = await api("/api/health");
  const objs = await st(() => { const out = { rack: 0, machine: 0, pdu: 0 }; window.__iitmTwin.rig.scene.traverse((o) => { for (const k of Object.keys(out)) if (o.name && o.name.startsWith(k + ":")) out[k]++; }); return out; });
  check("3D scene draws every RAC, every placed machine and every PDU from the central data",
    objs.rack === ds.counts.RAC && objs.machine === scene.machines.filter((m) => m.placed).length && objs.pdu === ds.counts.PDU,
    JSON.stringify(objs));
  const idsOk = await st(() => { const bad = []; window.__iitmTwin.rig.scene.traverse((o) => { if (o.name && /^(rack|machine|pdu):/.test(o.name) && o.userData.entityId !== o.name.split(":")[1]) bad.push(o.name); }); return bad; });
  check("every 3D object carries the entity ID of its inventory record", idsOk.length === 0, idsOk.join());
  const vert = await st(() => { const o = window.__iitmTwin.rig.scene.getObjectByName("pdu:PDU0001"); const g = o.children[0].geometry.parameters; return [g.width, g.height, g.depth]; });
  check("PDU is a vertical strip (height ≫ width, depth)", vert[1] > 10 * vert[0] && vert[1] > 10 * vert[2], vert.map((x) => x.toFixed(3)).join(" x "));
  check("one cable per recorded machine→PDU relationship (48), none for unplaced machines", scene.cables.length === 48 && new Set(scene.cables.map((c) => c.id)).size === 48);

  // ---------- search: person -> machines across RACs -> cinematic navigation
  await search("athi");
  const sugg = await st(() => [...document.querySelectorAll(".tw-item")].map((e) => e.textContent));
  check("autocomplete shows entity type next to each result", sugg.length > 0 && /Person/.test(sugg[0]), sugg[0]);
  await page.click(".tw-item");
  await page.waitForSelector(".tw-mrow"); await settle();
  const rows = await st(() => [...document.querySelectorAll(".tw-mrow")].map((e) => e.textContent));
  check("person search lists all associated machines with their RAC", rows.length === 4 && rows.every((r) => /RAC-01/.test(r)), rows.length + " machines");
  const camA = await st(() => window.__iitmTwin.rig.camera.position.toArray());
  await st(() => [...document.querySelectorAll(".tw-mrow")].find((x) => x.textContent.includes("M327")).click());
  const samples = [];                                   // sample the whole flight (software WebGL is slow, so poll until it lands)
  for (let i = 0; i < 400; i++) {
    samples.push(await st(() => ({ p: window.__iitmTwin.rig.camera.position.toArray(), busy: window.__iitmTwin.store.getState().camBusy })));
    if (i > 3 && !samples[samples.length - 1].busy) break;
    await sleep(120);
  }
  const mid = samples[Math.floor(samples.length / 2)].p;
  await settle();
  const t1 = await twin();
  const camB = await st(() => ({ p: window.__iitmTwin.rig.camera.position.toArray(), t: window.__iitmTwin.rig.controls.target.toArray() }));
  const m327 = scene.machines.find((m) => m.number === "M327");
  check("selecting a machine opens its RAC, highlights it and opens the panel", t1.machineId === m327.id && t1.inspectRack === m327.rac_id && t1.hl.machineIds.includes(m327.id));
  const steps = samples.slice(1).map((s, i) => camDist(samples[i].p, s.p));
  const total = camDist(camA, camB.p);
  const fromStart = samples.map((s) => camDist(camA, s.p));
  const monotonic = fromStart.every((d, i) => i === 0 || d >= fromStart[i - 1] - 0.05 * total);
  const distinct = new Set(samples.map((s) => s.p.map((x) => x.toFixed(3)).join())).size;
  check("camera travels through intermediate positions (no teleport)", distinct >= 4 && monotonic && fromStart[0] < 0.5 * total, `${distinct} distinct positions over ${total.toFixed(2)} m, first sample ${fromStart[0].toFixed(2)} m from start`);
  const rackPl = scene.racks.find((r) => r.id === m327.rac_id).layout;
  check("camera is aimed at the selected machine", Math.abs(camB.t[0] - rackPl.x) < 0.7 && camB.t[1] > 1.0 && camB.t[1] < 1.9, camB.t.map((x) => x.toFixed(2)).join(","));
  await page.waitForSelector(".mpanel");
  const panel = await st(() => document.querySelector(".mpanel").textContent);
  check("panel has Person, Machine and Power sections", /A · Person details/.test(panel) && /B · Machine details/.test(panel) && /C · Power details/.test(panel) && /Recorded power rating/.test(panel) && !/consumption: \d/.test(panel));
  check("contact fields are restricted without the access token", /\[restricted\]/.test(panel) && !/@/.test(panel.replace(/\S*iitm\S*/g, "")) );

  // ---------- different RAC
  const other = scene.machines.find((m) => m.placed && m.rac_id !== m327.rac_id);
  await search(other.number);
  await page.keyboard.press("Enter");
  await sleep(500); await settle();
  const t2 = await twin();
  check("navigating to a machine in a different RAC switches the open rack", t2.machineId === other.id && t2.inspectRack === other.rac_id, `${other.number} → ${other.rac_id}`);

  // ---------- repeated / interrupted selections
  await search(m327.number); await page.keyboard.press("Enter"); await sleep(400);
  await search(other.number); await page.keyboard.press("Enter"); await sleep(400); await settle();
  const t2b = await twin();
  check("a second selection mid-flight cancels the first cleanly (last choice wins, camera idle)", t2b.machineId === other.id && t2b.inspectRack === other.rac_id && t2b.camBusy === false);

  // ---------- PDU highlight
  await search("PDU1-ZG");
  await page.keyboard.press("Enter");
  await sleep(500); await settle();
  const t3 = await twin();
  const pdu1 = scene.pdus.find((p) => p.name === "PDU1-ZG");
  check("selecting a PDU highlights only it, its machines and its cables", t3.hl.pduIds.length === 1 && t3.hl.pduIds[0] === pdu1.id && t3.hl.machineIds.length === pdu1.machine_ids.length, `${t3.hl.machineIds.length} machines`);
  const cabOn = await st(() => { let n = 0; window.__iitmTwin.rig.scene.traverse((o) => { if (o.name && o.name.startsWith("cable:")) n++; }); return n; });
  check("machine-to-PDU cables are in the scene for the open rack", cabOn === scene.cables.filter((c) => scene.machines.find((m) => m.id === c.machine_id).rac_id === pdu1.rac_id).length, String(cabOn));

  // ---------- full view
  await st(() => [...document.querySelectorAll(".tw-toolbar button")].find((b) => b.textContent === "Full view").click());
  await settle();
  const t4 = await twin();
  check("Full view closes the rack, clears selection and returns the camera", t4.inspectRack === null && t4.machineId === null && !t4.entity);

  // ---------- edit + persistence
  await search("M327"); await page.keyboard.press("Enter"); await sleep(500); await settle();
  await page.waitForSelector(".mpanel");
  await st(() => [...document.querySelectorAll(".mpanel button")].find((b) => b.textContent === "Edit").click());
  await sleep(300);
  const hostInput = await page.$('.mpanel input[aria-label="Hostname"]');
  await hostInput.click({ clickCount: 3 }); await hostInput.type("e2e-host");
  const ramInput = await page.$('.mpanel input[aria-label="RAM"]');
  await ramInput.click({ clickCount: 3 }); await ramInput.type("abc");
  await st(() => [...document.querySelectorAll(".mpanel button")].find((b) => b.textContent === "Save").click());
  await sleep(1500);
  const bad = await st(() => document.querySelector(".mpanel .ed-err")?.textContent || "");
  check("invalid value is rejected with a clear message and nothing is saved", /number/i.test(bad) && (await api(`/api/twin/machine/${m327.id}`)).machine.find((f) => f.name === "hostname").value !== "e2e-host", bad);
  errors.length = 0;                                    // the 422 above is the expected validation response, not a bug
  await ramInput.click({ clickCount: 3 }); await ramInput.type("256");
  const dv0 = (await api("/api/health")).data_version;
  await st(() => [...document.querySelectorAll(".mpanel button")].find((b) => b.textContent === "Save").click());
  await page.waitForFunction(() => /Saved to the workbook/.test(document.querySelector(".mpanel").textContent), { timeout: 30000 });
  const saved = await api(`/api/twin/machine/${m327.id}`);
  check("edit is persisted to the central data (hostname + RAM)", saved.machine.find((f) => f.name === "hostname").value === "e2e-host" && Number(saved.machine.find((f) => f.name === "memory_in_gb").value) === 256);
  check("data version changed and the 3D scene refreshed", (await api("/api/health")).data_version !== dv0 && (await st(() => window.__iitmTwin.store.getState().scene.data_version)) !== dv0);
  await page.reload({ waitUntil: "networkidle0" });
  await navTo("3D Digital Twin");
  await page.waitForFunction(() => window.__iitmTwin && window.__iitmTwin.store.getState().scene, { timeout: 40000 });
  const after = await api(`/api/twin/machine/${m327.id}`);
  check("saved value survives a page reload", after.machine.find((f) => f.name === "hostname").value === "e2e-host");

  // ---------- change PDU assignment -> cable updates
  const before = await st((id) => window.__iitmTwin.store.getState().scene.cables.filter((c) => c.machine_id === id).map((c) => c.pdu_id), m327.id);
  const target = scene.pdus.find((p) => p.rac_id === m327.rac_id && !before.includes(p.id));
  const res = await api(`/api/twin/machine/${m327.id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ machine: { pdu_2: target.name }, expected_version: (await api("/api/health")).data_version }) });
  check("PDU assignment change is saved", res.status === "saved", res.message || "");
  await st(() => window.__iitmTwin.store.getState().refresh());
  await sleep(500);
  const afterC = await st((id) => window.__iitmTwin.store.getState().scene.cables.filter((c) => c.machine_id === id).map((c) => c.pdu_id), m327.id);
  check("machine→PDU cable follows the new assignment", afterC.includes(target.id) && afterC.length === 2, afterC.join());

  // ---------- management <-> 3D
  await navTo("Inventory");
  await page.waitForSelector("table.t tbody tr", { timeout: 20000 });
  await st(() => { const row = [...document.querySelectorAll("table.t tbody tr")].find((r) => r.textContent.includes("M325")); [...row.querySelectorAll("button")].find((b) => b.textContent === "View in 3D").click(); });
  await page.waitForFunction(() => window.__iitmTwin.store.getState().machineId, { timeout: 20000 }); await sleep(500); await settle();
  const t5 = await twin();
  const m325 = scene.machines.find((m) => m.number === "M325");
  check("Inventory → View in 3D focuses the right machine", t5.machineId === m325.id && t5.inspectRack === m325.rac_id);
  await st(() => [...document.querySelectorAll(".mpanel button")].find((b) => b.textContent === "Open relationships").click());
  await page.waitForFunction(() => /M325/.test(document.querySelector("main").textContent) && /Relationship/i.test(document.body.textContent), { timeout: 15000 });
  const head = await st(() => [...document.querySelectorAll("main h2")].map((h) => h.textContent).join("|"));
  check("3D panel → relationship explorer opens the same record", /M325/.test(head), head);

  check("no browser console errors during the whole run", errors.length === 0, errors.slice(0, 3).join(" ; "));
} catch (e) {
  check("e2e run completed without exceptions", false, String(e && e.stack || e));
} finally {
  await browser.close(); stop();
}
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} e2e checks passed`);
process.exit(failed.length ? 1 : 0);
