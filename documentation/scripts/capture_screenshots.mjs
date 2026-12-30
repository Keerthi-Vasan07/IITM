import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const puppeteer = require("../../frontend/node_modules/puppeteer-core");

const BASE = "http://127.0.0.1:5055";
const OUT = path.resolve("documentation/screenshots");
const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const ensure = (dir) => fs.mkdirSync(dir, { recursive: true });

async function clickNav(page, label) {
  await page.evaluate((text) => {
    const btns = Array.from(document.querySelectorAll("nav.nav button.item"));
    const b = btns.find((x) => x.textContent.trim().toLowerCase().includes(text.toLowerCase()));
    if (b) b.click();
  }, label);
  await wait(900);
}

async function shot(page, folder, file) {
  const dir = path.join(OUT, folder, "raw");
  ensure(dir);
  const full = path.join(dir, file);
  await page.screenshot({ path: full, fullPage: false });
  console.log("CAPTURED:", path.join(folder, "raw", file));
}

async function main() {
  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: "new",
    defaultViewport: { width: 1440, height: 900, deviceScaleFactor: 1 },
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  });
  const page = await browser.newPage();
  page.setDefaultTimeout(25000);

  await page.goto(BASE, { waitUntil: "networkidle2" });
  await wait(1200);

  // 1. Introduction & Dashboard
  await shot(page, "01-introduction", "landing-overview.png");
  await shot(page, "02-dashboard", "dashboard-overview.png");
  await page.evaluate(() => document.querySelector("main")?.scrollTo(0, 650));
  await wait(400);
  await shot(page, "02-dashboard", "dashboard-racks.png");
  await page.evaluate(() => document.querySelector("main")?.scrollTo(0, 0));

  // 2. Ask a question (Guided)
  await clickNav(page, "Ask a question");
  await wait(600);
  await shot(page, "05-global-search", "guided-questions.png");

  // 3. Inventory
  await clickNav(page, "Inventory");
  await wait(1000);
  await shot(page, "03-data-management", "inventory-view.png");

  // 4. Relationship Explorer (search person, tree, power paths)
  await clickNav(page, "Relationship explorer");
  await wait(600);
  const searchSel = 'input[aria-label="Search records"]';
  await page.type(searchSel, "M325");
  await wait(800);
  await shot(page, "05-global-search", "explorer-search.png");
  await page.evaluate(() => {
    const b = document.querySelector(".explorer button.list-btn");
    if (b) b.click();
  });
  await wait(900);
  await shot(page, "04-json-architecture", "explorer-entity-detail.png");
  await shot(page, "06-graph-search", "explorer-tree.png");

  // Click electrical paths tab if present
  await page.evaluate(() => {
    const btns = Array.from(document.querySelectorAll("button"));
    const b = btns.find((x) => /path|power|electrical/i.test(x.textContent));
    if (b) b.click();
  });
  await wait(800);
  await shot(page, "07-relationships", "explorer-power-paths.png");

  // 5. Analytics
  await clickNav(page, "Analytics");
  await wait(1000);
  await shot(page, "09-power-management", "analytics-view.png");

  // 6. Data quality (Troubleshooting)
  await clickNav(page, "Data quality");
  await wait(900);
  await shot(page, "15-troubleshooting", "data-quality.png");

  // 7. Advanced query builder
  await clickNav(page, "Advanced query");
  await wait(800);
  await shot(page, "12-query-builder", "query-builder.png");

  // 8. Saved and history
  await clickNav(page, "Saved and history");
  await wait(700);
  await shot(page, "13-reports", "saved-history.png");

  // 9. Data management
  await clickNav(page, "Data management");
  await wait(800);
  await shot(page, "03-data-management", "data-management.png");

  // 10. Settings
  await clickNav(page, "Settings");
  await wait(700);
  await shot(page, "14-settings", "settings-page.png");

  // 11. 3D Digital Twin
  await clickNav(page, "3D Digital Twin");
  await wait(3500);
  await shot(page, "10-digital-twin", "twin-overview.png");

  // Twin global search with person
  const twSearch = 'input[aria-label="Search infrastructure"]';
  await page.type(twSearch, "Athi");
  await wait(800);
  await shot(page, "10-digital-twin", "twin-search-person.png");
  await page.keyboard.press("Escape");
  await wait(400);

  // 12. Dedicated 2D Floor Layout Editor
  await page.evaluate(() => {
    const btns = Array.from(document.querySelectorAll("button"));
    const b = btns.find((x) => x.textContent.includes("Floor Layout Editor"));
    if (b) b.click();
  });
  await wait(1200);
  await shot(page, "11-floor-editor", "floor-editor-overview.png");

  // Click Server Zone in sidebar list to show selected zone settings & tile grid
  await page.evaluate(() => {
    const btns = Array.from(document.querySelectorAll("aside button"));
    const b = btns.find((x) => x.textContent.includes("Server Zone"));
    if (b) b.click();
  });
  await wait(600);
  await shot(page, "11-floor-editor", "floor-editor-zone-selected.png");

  // Open Floor Properties panel
  await page.evaluate(() => {
    const btns = Array.from(document.querySelectorAll("button"));
    const b = btns.find((x) => x.textContent.includes("Floor Properties"));
    if (b) b.click();
  });
  await wait(500);
  await shot(page, "11-floor-editor", "floor-editor-floor-properties.png");

  // Close editor and return to 3D view
  await page.evaluate(() => {
    const btns = Array.from(document.querySelectorAll("button"));
    const b = btns.find((x) => x.textContent.includes("Back to 3D View"));
    if (b) b.click();
  });
  await wait(1200);
  await shot(page, "10-digital-twin", "twin-with-zones.png");

  await browser.close();
  console.log("ALL SCREENSHOTS CAPTURED.");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
