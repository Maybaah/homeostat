// Captures the README screenshots and the hero clip from a running dev server (npm run dev).
// Usage: node scripts/readme-shots.mjs [welcome home senses people metabolism hears hardware processes clip]
import { chromium } from "playwright";
import { mkdirSync, readdirSync, renameSync, rmSync } from "node:fs";
import { resolve } from "node:path";

const OUT = resolve(process.env.SHOTS_DIR ?? "../docs/assets");
const BASE = process.env.BASE_URL ?? "http://localhost:5173";
const SCALE = Number(process.env.SHOTS_SCALE ?? 1.5);
const SEEK = process.env.SHOTS_SEEK ?? "20:16";
const FRIDGE = resolve("../tools/sim-devices/assets/fridge/fridge-01.jpg");
const ENGINE = `${BASE}/engine`;
const only = process.argv.slice(2);
mkdirSync(OUT, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const want = (name) => only.length === 0 || only.includes(name);
const control = (body) =>
  fetch(`${ENGINE}/twin/control`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }).catch(() => {});

const browser = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
const init = () => {
  try {
    localStorage.setItem("homeostat.theme", "dark");
  } catch {}
};

async function step(name, run) {
  try {
    await run();
  } catch (error) {
    console.error(`${name}: ${String(error.message ?? error).split("\n")[0]}`);
  }
}

// The evening, when all three housemates share the living room. Presence restarts from a flat prior
// after a seek, so the twin runs fast for a moment before the clock is slowed for stable frames.
await control({ action: "seek", t: SEEK });
await control({ action: "speed", speed: 10 });
await sleep(15000);
await control({ action: "speed", speed: 1 });

const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SCALE });
await context.addInitScript(init);
const page = await context.newPage();
const shot = (name) => page.screenshot({ path: `${OUT}/${name}.png` });
const open = async (path, settle = 5000) => {
  await page.goto(`${BASE}${path}`, { waitUntil: "domcontentloaded" });
  await sleep(settle);
};

await open("/", 2500);
if (want("welcome")) await shot("welcome");
await page.keyboard.press("Escape");
await sleep(500);

if (want("home")) {
  await step("home", async () => {
    await page.waitForSelector('[data-tour="home-house"][data-ready="true"]', { timeout: 60000 });
    await sleep(7000);
    await shot("home-3d");
    await page.getByRole("radio", { name: "Graph" }).click();
    await sleep(3000);
    await shot("home-graph");
    await page.getByRole("radio", { name: "Plan" }).click();
    await sleep(3000);
    await shot("home-plan");
    await page.getByRole("radio", { name: "3D" }).click();
  });
}

if (want("people")) {
  await step("people", async () => {
    await open("/people", 5000);
    await page.getByRole("radio", { name: "Light" }).click().catch(() => {});
    await sleep(2000);
    await shot("people");
  });
}

if (want("metabolism")) {
  await step("metabolism", async () => {
    await open("/metabolism", 7000);
    await shot("metabolism");
  });
}

if (want("hears")) {
  await step("hears", async () => {
    await open("/hears", 3000);
    await page.getByRole("button", { name: "Running water", exact: true }).click();
    await sleep(6500);
    await shot("hears");
  });
}

if (want("hardware")) {
  await step("hardware", async () => {
    await open("/hardware", 3000);
    await page.getByRole("radio", { name: "Local" }).click();
    await page.locator('input[type="file"]').first().setInputFiles(FRIDGE);
    await sleep(12000);
    await shot("hardware");
  });
}

if (want("processes")) {
  await step("processes", async () => {
    await open("/processes", 7000);
    await shot("processes");
  });
}

if (want("senses")) {
  await step("senses", async () => {
    await open("/senses", 3000);
    await control({ action: "speed", speed: 10 });
    await page.waitForFunction(() => !/room is empty/i.test(document.body.innerText), null, { timeout: 60000 }).catch(() => {});
    await page.getByRole("button", { name: "Kettle" }).first().click();
    await sleep(7000);
    await page.getByRole("button", { name: "Door slam" }).click();
    await sleep(2500);
    await control({ action: "speed", speed: 1 });
    await sleep(1500);
    await shot("senses");
  });
}

await context.close();

if (want("clip")) {
  await step("clip", async () => {
    const dir = `${OUT}/.clip`;
    const video = await browser.newContext({ viewport: { width: 1280, height: 800 }, recordVideo: { dir, size: { width: 1280, height: 800 } } });
    await video.addInitScript(() => {
      try {
        localStorage.setItem("homeostat.theme", "dark");
        localStorage.setItem("homeostat.welcome", "seen");
      } catch {}
    });
    const p = await video.newPage();
    await p.goto(`${BASE}/`, { waitUntil: "domcontentloaded" });
    await p.keyboard.press("Escape").catch(() => {});
    await p.waitForSelector('[data-tour="home-house"][data-ready="true"]', { timeout: 60000 });
    await sleep(5000);
    console.log(`clip-start ${Date.now()}`);
    await sleep(2500);
    await p.getByRole("radio", { name: "Plan" }).click();
    await sleep(3000);
    await p.getByRole("radio", { name: "Graph" }).click();
    await sleep(3500);
    await p.getByRole("radio", { name: "3D" }).click();
    await sleep(4000);
    await video.close();
    const file = readdirSync(dir).find((f) => f.endsWith(".webm"));
    if (file) renameSync(`${dir}/${file}`, `${OUT}/home-morph.webm`);
    rmSync(dir, { recursive: true, force: true });
  });
}

await control({ action: "speed", speed: 10 });
await browser.close();
