// Browser end-to-end test of the workbook editor against a throw-away copy of the workbook.
// Uses the system Chrome/Edge. Run: cd frontend && npm run build && node e2e/editor.mjs
import { spawn } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import puppeteer from "puppeteer-core";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../..");
const PORT = process.env.E2E_PORT || "5096";
const BASE = `http://127.0.0.1:${PORT}`;
const fixture = join(root, "tests", "fixtures", "baseline");   // pinned copy of the original workbook; never the live files
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const check = (n, ok, d = "") => { results.push(ok); console.log(`${ok ? "PASS" : "FAIL"}  ${n}${d ? "  - " + d : ""}`); };
const chrome = [process.env.CHROME, "C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "/usr/bin/google-chrome", "/usr/bin/chromium"].find((p) => p && existsSync(p));
if (!chrome) { console.log("No Chrome/Edge found; set CHROME"); process.exit(2); }

const tmp = mkdtempSync(join(tmpdir(), "iitm-ed-"));
cpSync(join(fixture, "data"), join(tmp, "data"), { recursive: true });
cpSync(join(fixture, "dataset_v1.xlsx"), join(tmp, "dataset_v1.xlsx"));
mkdirSync(join(tmp, "storage"));
cpSync(join(fixture, "storage", "layout.json"), join(tmp, "storage", "layout.json"));
const py = process.env.E2E_PYTHON || "python";
const server = spawn(py, ["-c", `
from backend.app import create_app
s=${JSON.stringify(tmp)}
create_app(data_dir=s+'/data', storage_dir=s+'/storage', workbook_path=s+'/dataset_v1.xlsx', watch=False).run(host='127.0.0.1', port=${PORT}, threaded=True)`],
  { cwd: root, stdio: "ignore", env: { ...process.env, IITM_EDIT_TOKEN: "" } });
const stop = () => { try { server.kill(); } catch {} try { rmSync(tmp, { recursive: true, force: true }); } catch {} };
process.on("exit", stop);
for (let i = 0; i < 80; i++) { try { if ((await fetch(BASE + "/api/health")).ok) break; } catch {} await sleep(250); }
const J = async (p, o) => (await fetch(BASE + p, o)).json();

const browser = await puppeteer.launch({ executablePath: chrome, headless: "new", args: ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"], defaultViewport: { width: 1400, height: 900 } });
const page = await browser.newPage();
page.setDefaultTimeout(60000);
page.on("dialog", (d) => d.accept());
const errors = [];
page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
const click = (text) => page.evaluate((t) => { const b = [...document.querySelectorAll("button")].find((x) => x.textContent.trim().startsWith(t) && !x.disabled); if (!b) throw new Error("no button " + t); b.click(); }, text);
const typeInto = async (label, v) => { const sel = `[aria-label="${label}"]`; await page.click(sel, { clickCount: 3 }); await page.keyboard.press("Backspace"); await page.type(sel, v); };
try {
  await page.goto(BASE + "/", { waitUntil: "networkidle0" });
  await page.evaluate(() => [...document.querySelectorAll("nav button")].find((b) => b.textContent.includes("3D Digital Twin")).click());
  await page.waitForFunction(() => window.__iitmTwin && window.__iitmTwin.store.getState().scene, { timeout: 60000 });
  await sleep(1500);
  // ---- Scenario 2: create a RAC through the 3D interface -> worksheet in the XLSX, listed as unplaced
  await click("Manage");
  await page.waitForSelector("[aria-label='New RAC name']");
  await typeInto("New RAC name", "RAC-09");
  await click("Create RAC");
  await page.waitForFunction(() => [...document.querySelectorAll("[data-testid=unplaced-racs] b")].some((n) => n.textContent === "RAC-09"), { timeout: 30000 });
  const wb = await J("/api/workbook");
  check("RAC created in 3D appears as a worksheet in the workbook", wb.sheets.some((s) => s.name === "RAC-09" && s.rac_id));
  const sc = await J("/api/twin/scene");
  const r9 = sc.racks.find((r) => r.name === "RAC-09");
  check("new RAC is unplaced (not auto-placed)", r9 && r9.layout.placed === false && sc.unplaced.length === 1);
  // ---- manual placement
  await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => b.getAttribute("aria-label") === "Place RAC-09 in the arena").click());
  await sleep(1200);
  await page.evaluate(() => window.__iitmTwin.store.getState().carry && 0);
  const carry = await page.evaluate(() => window.__iitmTwin.store.getState().carry);
  check("Place puts the RAC in carry mode", carry && carry.id === r9.id);
  const put = await fetch(BASE + "/api/twin/layout", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ racks: { [r9.id]: { x: 6, z: 3, rotation: 0, placed: true } } }) });
  check("manual placement saved", put.ok);
  // ---- floor
  const before = (await J("/api/twin/scene")).racks.map((r) => [r.id, r.layout.x, r.layout.z].join());
  await page.evaluate(() => window.__iitmTwin.store.getState().refresh());
  await sleep(500);
  await click("Floor");
  await page.waitForSelector("[aria-label='Increase width']");
  await page.click("[aria-label='Increase width']");
  await page.waitForFunction(() => window.__iitmTwin.store.getState().scene.floor.width === 21, { timeout: 15000 });
  const after = (await J("/api/twin/scene")).racks.map((r) => [r.id, r.layout.x, r.layout.z].join());
  check("floor widened by 1 m and no rack moved", JSON.stringify(before) === JSON.stringify(after));
  // ---- export through the UI (download is exercised by the API; here the panel must render)
  await click("3D export");
  await page.waitForSelector("[aria-label='Export format']");
  check("export panel renders", true);
  const exp = await fetch(BASE + `/api/twin/export?format=obj&scope=rac&racs=${r9.id}`, {});
  check("OBJ export returns a ZIP", exp.ok && (exp.headers.get("content-type") || "").includes("zip"), exp.headers.get("content-type"));
  // ---- Scenario 4: machine created through the 3D interface lands in the workbook, once
  await click("Manage");
  await page.evaluate((id) => window.__iitmTwin.store.setState({ inspectRack: id, manage: true }), r9.id);
  await click("RACs");
  await page.waitForSelector("[aria-label='Machine number *']", { timeout: 15000 });
  await typeInto("Machine number *", "E2E-M1");
  await typeInto("Hostname", "e2e-host");
  await typeInto("IP address", "10.9.8.7");
  await typeInto("Bottom U", "5"); await typeInto("Size in U", "2");
  await click("Add machine");
  await page.waitForFunction(() => window.__iitmTwin.store.getState().scene.machines.some((m) => m.number === "E2E-M1"), { timeout: 30000 });
  const sc2 = await J("/api/twin/scene");
  const made = sc2.machines.filter((m) => m.number === "E2E-M1");
  check("machine created in 3D exists exactly once in the inventory and in RAC-09", made.length === 1 && made[0].rac_id === r9.id);
  const sheet9 = await J("/api/workbook/sheet/RAC-09");
  check("machine row is in the RAC-09 worksheet of the XLSX", sheet9.cells.some((c) => c[2] === "E2E-M1") && sheet9.cells.some((c) => c[2] === "10.9.8.7"));
  // ---- move then delete through the dock
  await page.evaluate((id) => window.__iitmTwin.store.setState({ machineId: id }), made[0].id);
  await page.waitForSelector(".tw-dock");
  await click("Delete machine");
  await page.waitForFunction(() => !window.__iitmTwin.store.getState().scene.machines.some((m) => m.number === "E2E-M1"), { timeout: 30000 });
  check("machine deleted through the UI is removed from the workbook-backed scene", true);
  // ---- email search shows what matched
  await click("Manage");
  await page.click('input[aria-label="Search infrastructure"]');
  await page.type('input[aria-label="Search infrastructure"]', "athi@iitm.ac.in");
  await page.waitForSelector(".tw-item", { timeout: 15000 });
  const item = await page.$eval(".tw-item", (n) => n.textContent);
  check("email search finds the person with matched field and related machines", /Athi/.test(item) && /Email/.test(item) && /M325/.test(item), item.slice(0, 120));
  check("the person result shows e-mail, department and the RAC", /athi@iitm\.ac\.in/.test(item) && /BT/.test(item) && /RAC-01/.test(item), item.slice(0, 200));
  await page.click('input[aria-label="Search infrastructure"]', { clickCount: 3 });
  await page.type('input[aria-label="Search infrastructure"]', "+91 94637-26318");
  await page.waitForFunction(() => /Matched Alternate contact/.test((document.querySelector(".tw-item") || {}).textContent || ""), { timeout: 15000 });
  const byPhone = await page.$eval(".tw-item", (n) => n.textContent);
  check("mobile-number search (any formatting) finds the same person, matched on the phone number", /Athi/.test(byPhone) && /Matched Alternate contact: 9463726318/.test(byPhone), byPhone.slice(0, 160));
  // ---- query report downloads
  await page.evaluate(() => [...document.querySelectorAll("nav button")].find((b) => b.textContent.includes("Advanced query")).click());
  await sleep(800);
  await click("Run");
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some((b) => b.textContent.startsWith("Excel (.xlsx)")), { timeout: 30000 });
  check("Download report buttons appear after a query runs", true);
  const rep = await fetch(BASE + "/api/query/report", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ spec: { version: 1, from: { entity: "MACHINE" } }, format: "pdf" }) });
  const buf = Buffer.from(await rep.arrayBuffer());
  check("PDF report is a real PDF", rep.ok && buf.slice(0, 4).toString() === "%PDF", `${buf.length} bytes`);
} catch (e) {
  check("e2e run", false, e.message);
}
const bad = errors.filter((e) => !/favicon|Failed to load resource.*404|WebGL|GPU stall|swiftshader/i.test(e));
check("no console errors", bad.length === 0, bad.slice(0, 3).join(" | "));
await browser.close();
stop();
process.exit(results.every(Boolean) ? 0 : 1);
