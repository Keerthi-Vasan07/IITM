import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const puppeteer = require("../../frontend/node_modules/puppeteer-core");

const BASE = "http://127.0.0.1:5056";
const ORIG = path.resolve("query-doc/screenshots/original");
const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
fs.mkdirSync(ORIG, { recursive: true });

async function shot(page, name) {
  const p = path.join(ORIG, name);
  await page.screenshot({ path: p, fullPage: false });
  console.log("CAPTURED:", name);
}

async function clickBtn(page, text) {
  await page.evaluate((t) => {
    const b = Array.from(document.querySelectorAll("button")).find((x) => x.textContent.trim().includes(t));
    if (b) b.click();
  }, text);
  await wait(500);
}

async function main() {
  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: "new",
    defaultViewport: { width: 1440, height: 900, deviceScaleFactor: 1 },
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });
  const page = await browser.newPage();
  page.setDefaultTimeout(25000);
  await page.goto(BASE, { waitUntil: "networkidle2" });
  await wait(1000);

  // Open Advanced query
  await page.evaluate(() => {
    const b = Array.from(document.querySelectorAll("nav.nav button.item")).find((x) => x.textContent.includes("Advanced query"));
    if (b) b.click();
  });
  await wait(900);
  await shot(page, "01-qb-overview.png");

  // Entity selector & Find record
  await page.type('input[aria-label="Find record"]', "M325");
  await clickBtn(page, "Find");
  await wait(600);
  await shot(page, "02-entity-selector-find.png");

  // Clear find & add filter condition
  await clickBtn(page, "Add filter");
  await wait(400);
  await shot(page, "03-filter-conditions.png");

  // Add second condition + group for AND/OR
  await clickBtn(page, "Add condition");
  await clickBtn(page, "Add group");
  await wait(400);
  await shot(page, "04-and-or-groups.png");

  // Scroll to Relationship & Calculate sections
  await page.evaluate(() => window.scrollTo(0, 520));
  await wait(300);
  await page.select('select[aria-label="Reach entity"]', "RAC");
  await clickBtn(page, "Show shortest paths");
  await wait(500);
  await shot(page, "05-relationship-paths.png");

  // Add path & Add calculation + grouping
  await clickBtn(page, "Add path");
  await wait(300);
  await clickBtn(page, "Add calculation");
  await clickBtn(page, "Add grouping");
  await wait(400);
  await page.evaluate(() => window.scrollTo(0, 820));
  await wait(300);
  await shot(page, "06-calculate-and-group.png");

  // Scroll to Sort & Limit
  await page.evaluate(() => window.scrollTo(0, 1280));
  await wait(300);
  await shot(page, "07-columns-sort-limit.png");

  // Scroll back up, Load an example preset and Run query
  await page.evaluate(() => window.scrollTo(0, 0));
  await wait(300);
  await page.evaluate(() => {
    const sel = document.querySelector('select[aria-label="Load an example"]');
    if (sel && sel.options.length > 1) {
      sel.selectedIndex = 1;
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    }
  });
  await wait(600);
  await clickBtn(page, "Run query");
  await wait(1100);
  await shot(page, "08-query-executed-top.png");

  // Scroll down to Report export + Result table
  await page.evaluate(() => {
    const el = document.querySelector('div[aria-label="Download report"]');
    if (el) el.scrollIntoView({ behavior: "instant", block: "start" });
    else window.scrollTo(0, 1450);
  });
  await wait(400);
  await shot(page, "09-results-and-export.png");

  // Switch to Chart tab if available
  await page.evaluate(() => {
    const b = Array.from(document.querySelectorAll('button[role="tab"]')).find((x) => x.textContent.includes("Chart"));
    if (b) b.click();
  });
  await wait(500);
  await shot(page, "10-results-chart-tab.png");

  // Edit JSON view
  await page.evaluate(() => window.scrollTo(0, 260));
  await clickBtn(page, "Edit JSON");
  await wait(400);
  await shot(page, "11-json-editor-and-save.png");

  // Save query and open Saved & History
  await page.type('input[aria-label="Query name"]', "Manual Demo Query");
  await clickBtn(page, "Save as new");
  await wait(600);
  await page.evaluate(() => {
    const b = Array.from(document.querySelectorAll("nav.nav button.item")).find((x) => x.textContent.includes("Saved and history"));
    if (b) b.click();
  });
  await wait(800);
  await shot(page, "12-saved-and-history.png");

  await browser.close();
  console.log("ALL QB SCREENSHOTS CAPTURED.");
}

main().catch((e) => { console.error(e); process.exit(1); });
