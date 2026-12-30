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
const PORT = process.env.E2E_PORT || "5097";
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

const browser = await puppeteer.launch({ executablePath: chrome, headless: "new", args: ["--no-sandbox"], defaultViewport: { width: 1400, height: 900 } });
const page = await browser.newPage();
page.setDefaultTimeout(60000);
const errors = [];
page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
try {
  await page.goto(BASE + "/", { waitUntil: "networkidle0" });
  await page.evaluate(() => [...document.querySelectorAll("nav button")].find((b) => b.textContent.includes("Excel")).click());
  await page.waitForFunction(() => window.__iitmSheets && document.querySelector("[data-testid=univer-host] canvas"), { timeout: 60000 });
  await sleep(2500);
  const info = await page.evaluate(() => {
    const wb = window.__iitmSheets.getActiveWorkbook();
    return { sheets: wb.getSheets().map((s) => s.getSheetName()), a1: wb.getSheetByName("RAC-01").getRange("A1").getValue() };
  });
  check("editor loads the real workbook sheets", info.sheets.includes("RAC-01") && info.sheets.includes("RAC-02"), JSON.stringify(info));
  const tabs = await page.$$eval("[aria-label=Worksheets] [role=tab]", (n) => n.map((b) => b.textContent));
  check("worksheet tabs shown", tabs.some((t) => t.startsWith("RAC-01")) && tabs.some((t) => t.startsWith("RAC-02")), tabs.join("|"));

  await page.evaluate(() => { window.__iitmDebugCmds = []; });
  const before = await J("/api/workbook/sheet/RAC-01");
  // pick a text cell in the header row (row 0) to edit
  const target = before.cells.find((c) => c[0] === 1 && typeof c[2] === "string" && c[2].length > 0 && !c[3]);
  const addr = await page.evaluate(([r, c]) => {
    const sh = window.__iitmSheets.getActiveWorkbook().getSheetByName("RAC-01");
    sh.getRange(r, c).setValue("E2E-EDIT");
    return r + "," + c;
  }, [target[0], target[1]]);
  await sleep(500);
  const dirtyShown = await page.$eval("body", (b) => b.textContent.includes("Unsaved changes"));
  check("unsaved-changes indicator appears after an edit", dirtyShown);
  await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => b.textContent.includes("Save to workbook")).click());
  await page.waitForFunction(() => /^(Loaded|No changes)/.test(document.querySelector("[role=status]").textContent) && !document.body.textContent.includes("Unsaved"), { timeout: 30000 });
  const after = await J("/api/workbook/sheet/RAC-01");
  const cell = after.cells.find((c) => c[0] === target[0] && c[1] === target[1]);
  check("edit persisted into the actual XLSX", cell && cell[2] === "E2E-EDIT", addr + " " + JSON.stringify(cell) + " status=" + (await page.$eval("[role=status]", (n) => n.textContent)));
  const same = after.cells.filter((c) => !(c[0] === target[0] && c[1] === target[1])).length === before.cells.length - 1;
  check("no other cells were lost", same, `${after.cells.length} vs ${before.cells.length}`);
  check("merges preserved", after.merges.length === before.merges.length, `${after.merges.length}`);
  const sheet2 = await J("/api/workbook/sheet/RAC-02");
  check("other worksheet untouched", sheet2.cells.length > 100);

  // ---------------- contact details: visible, editable, persisted, searchable (single administrator)
  const body = await page.$eval("body", (b) => b.textContent);
  check("no FIELD_RESTRICTED / authorised-access warning in the editor", !/FIELD_RESTRICTED|restricted contact|authorised access/i.test(body));
  const real = await J("/api/workbook/sheet/RAC-01");
  check("API returns real e-mail values (no [restricted])", real.cells.some((c) => c[2] === "athi@iitm.ac.in") && !real.cells.some((c) => c[2] === "[restricted]"));
  const hdr = Object.fromEntries(real.cells.filter((c) => c[0] === 0).map((c) => [String(c[2]).trim().toUpperCase(), c[1]]));
  const mailCol = hdr["MAIL ID"], mobCol = hdr["MOBILE NO"];
  const rows = real.cells.filter((c) => c[1] === mailCol && c[2] === "athi@iitm.ac.in").map((c) => c[0]);
  const grid = await page.evaluate(([r, c]) => window.__iitmSheets.getActiveWorkbook().getSheetByName("RAC-01").getRange(r, c).getValue(), [rows[0], mailCol]);
  check("the grid shows the actual e-mail address", grid === "athi@iitm.ac.in", String(grid));
  await page.evaluate(([rows, mailCol, mobCol]) => {
    const sh = window.__iitmSheets.getActiveWorkbook().getSheetByName("RAC-01");
    for (const r of rows) { sh.getRange(r, mailCol).setValue("athi.edited@iitm.ac.in"); sh.getRange(r, mobCol).setValue("+91 98765 43210"); }
  }, [rows, mailCol, mobCol]);
  await page.waitForFunction(() => document.body.textContent.includes("Unsaved changes"), { timeout: 15000 });
  await page.evaluate(() => [...document.querySelectorAll("button")].find((b) => b.textContent.includes("Save to workbook")).click());
  await page.waitForFunction(() => !document.body.textContent.includes("Unsaved"), { timeout: 30000 });
  const saveStatus = await page.$eval("[role=status]", (n) => n.textContent);
  const saved = await J("/api/workbook/sheet/RAC-01");
  check("edited e-mail and mobile are saved to the XLSX exactly as typed",
    saved.cells.some((c) => c[0] === rows[0] && c[1] === mailCol && c[2] === "athi.edited@iitm.ac.in") &&
    saved.cells.some((c) => c[0] === rows[0] && c[1] === mobCol && c[2] === "+91 98765 43210"), saveStatus);
  await page.reload({ waitUntil: "networkidle0" });
  await page.evaluate(() => [...document.querySelectorAll("nav button")].find((b) => b.textContent.includes("Excel")).click());
  await page.waitForFunction(() => window.__iitmSheets && document.querySelector("[data-testid=univer-host] canvas"), { timeout: 60000 });
  await sleep(2500);
  const reopened = await page.evaluate(([r, m, mo]) => {
    const sh = window.__iitmSheets.getActiveWorkbook().getSheetByName("RAC-01");
    return [sh.getRange(r, m).getValue(), sh.getRange(r, mo).getValue()];
  }, [rows[0], mailCol, mobCol]);
  check("after reopening, the grid still shows both edits", reopened[0] === "athi.edited@iitm.ac.in" && reopened[1] === "+91 98765 43210", JSON.stringify(reopened));
  const person = await J("/api/entity/PERSON0001");
  check("same person (ID preserved), no duplicate created", person.record && person.record.email === "athi.edited@iitm.ac.in" && person.record.mobile_no === "+91 98765 43210");
  for (const q of ["athi.edited@iitm.ac.in", "9876543210", "+91 98765-43210", "Athi Narayanan"]) {
    const r = await J("/api/twin/search?q=" + encodeURIComponent(q));
    const hit = r.results.find((x) => x.id === "PERSON0001");
    check(`search "${q}" finds the person with machines and RACs`, hit && hit.person.machines.length > 0 && hit.person.racs.length > 0 && hit.person.department === "BT");
  }
} catch (e) {
  check("e2e run", false, e.message);
}
const bad = errors.filter((e) => !/favicon|Failed to load resource.*404/.test(e));
check("no console errors", bad.length === 0, bad.slice(0, 3).join(" | "));
await browser.close();
stop();
process.exit(results.every(Boolean) ? 0 : 1);
