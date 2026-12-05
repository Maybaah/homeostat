import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const OUT = process.env.SHOTS_DIR ?? "shots-3d";
const BASE = process.env.BASE_URL ?? "http://localhost:5192";
const ENGINE = `${BASE}/engine`;
const only = process.argv.slice(2);
mkdirSync(OUT, { recursive: true });

const json = (r) => r.text().then((t) => (t ? JSON.parse(t) : {}));
const post = (path, body) => fetch(`${ENGINE}${path}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }).then(json).catch(() => ({}));
const get = (path) => fetch(`${ENGINE}${path}`).then(json).catch(() => ({}));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const want = (name) => only.length === 0 || only.includes(name);

const browser = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
const problems = [];

async function open(width, height, theme = "dark") {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 });
  const page = await context.newPage();
  await page.addInitScript((t) => {
    try {
      localStorage.setItem("homeostat.theme", t);
      localStorage.removeItem("homeostat.home.mode");
    } catch {}
  }, theme);
  page.on("console", (m) => {
    if (m.type() === "error" || (m.type() === "warning" && /webgl|three/i.test(m.text()))) problems.push(`${m.type()}: ${m.text().slice(0, 300)}`);
  });
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message.slice(0, 300)}`));
  await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector('[data-tour="home-house"][data-ready="true"]', { timeout: 60000 });
  await sleep(5000);
  return page;
}

const shot = (page, name) => page.screenshot({ path: `${OUT}/${name}.png` });
const scene = (page, name) => page.locator('[data-tour="home-house"]').screenshot({ path: `${OUT}/${name}.png` });

async function stage(scenario, t) {
  await post("/home/reset", { preset: "uk-terrace" });
  if (scenario) await post("/twin/control", { action: "scenario", scenario });
  if (t) await post("/twin/control", { action: "seek", t });
  await post("/twin/control", { action: "play" });
}

if (want("default")) {
  await stage("morning-rush");
  await sleep(4000);
  let page = await open(1440, 900);
  await shot(page, "01-default-1440");
  await scene(page, "01-default-scene");
  await page.close();
  page = await open(1920, 1080);
  await shot(page, "02-default-1920");
  await page.close();
}

if (want("night")) {
  await stage("demo-day", "21:10");
  await post("/twin/control", { action: "speed", speed: 20 });
  await sleep(9000);
  await post("/twin/control", { action: "speed", speed: 1 });
  const page = await open(1440, 900);
  await scene(page, "03-night-lit");
  await page.getByRole("button", { name: "Explode floors" }).click();
  await sleep(3500);
  await scene(page, "04-night-stacked");
  await page.close();
}

if (want("noon")) {
  await stage("demo-day", "12:00");
  await sleep(4000);
  const page = await open(1440, 900);
  await scene(page, "05-noon");
  await page.getByRole("button", { name: "Top" }).click();
  await sleep(3000);
  await scene(page, "06-top");
  await page.getByRole("button", { name: "Front" }).click();
  await sleep(3000);
  await scene(page, "07-front");
  await page.close();
}

if (want("select")) {
  await stage("morning-rush");
  await sleep(3000);
  const page = await open(1440, 900);
  const box = await page.locator('[data-room-3d="bedroom"]').boundingBox();
  if (box) await page.mouse.click(box.x + 40, box.y + 30);
  await sleep(1500);
  await page.mouse.move(box ? box.x + 44 : 400, box ? box.y + 34 : 400);
  await sleep(800);
  await shot(page, "08-room-selected");
  await page.close();
}

if (want("walk") || want("drag")) {
  await stage("demo-day", "19:30");
  await post("/twin/control", { action: "speed", speed: 10 });
  await sleep(7000);
  await post("/twin/control", { action: "speed", speed: 1 });
  const page = await open(1440, 900);
  const person = page.locator("[data-person-3d]").first();
  const first = await person.boundingBox();
  const id = await page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.closest("[data-person-3d]")?.getAttribute("data-person-3d"), [first.x + first.width / 2, first.y + first.height / 2]);
  const before = ((await get("/presence")).beliefs ?? []).find((b) => b.person === id)?.room;
  const from = await person.boundingBox();
  const targetRoom = before === "bathroom" ? "bedroom" : "bathroom";
  const label = await page.locator(`[data-room-3d="${targetRoom}"]`).boundingBox();
  console.log("drag", id, "from", before, "to", targetRoom, JSON.stringify(from), JSON.stringify(label));
  if (from && label) {
    const sx = from.x + from.width / 2;
    const sy = from.y + from.height / 2;
    const ex = label.x + label.width / 2;
    const ey = label.y + label.height / 2;
    await page.mouse.move(sx, sy);
    await page.mouse.down();
    for (let i = 1; i <= 12; i += 1) {
      await page.mouse.move(sx + ((ex - sx) * i) / 12, sy + ((ey - sy) * i) / 12);
      await sleep(60);
    }
    await sleep(500);
    await scene(page, "09-drag-over-target");
    await page.mouse.up();
    await sleep(1200);
    const truth = ((await get("/twin/state")).truth ?? []).find((p) => p.person === id)?.room;
    console.log("twin truth after drop:", truth);
    await scene(page, "10-after-drop-ghost");
    let after = before;
    for (let i = 0; i < 40 && after !== targetRoom; i += 1) {
      await sleep(500);
      after = ((await get("/presence")).beliefs ?? []).find((b) => b.person === id)?.room;
      if (after === targetRoom) {
        await sleep(700);
        await scene(page, "11-mid-walk");
      }
    }
    console.log("belief after drag:", after, after === targetRoom ? "FOLLOWED" : "DID NOT FOLLOW");
    await sleep(3500);
    await scene(page, "12-belief-arrived");
  }
  await page.close();
}

if (want("leak")) {
  await stage("leak");
  await sleep(6000);
  const page = await open(1440, 900);
  await scene(page, "13-leak");
  await page.close();
}

if (want("kettle")) {
  await stage("kettle");
  await sleep(8000);
  const page = await open(1440, 900);
  await scene(page, "14-kettle");
  await page.close();
}

if (want("bare")) {
  await post("/home/reset", { preset: "bare" });
  await sleep(2500);
  const page = await open(1440, 900);
  await shot(page, "15-bare");
  await page.close();
  await post("/home/reset", { preset: "uk-terrace" });
}

if (want("light")) {
  await stage("demo-day", "19:40");
  await post("/twin/control", { action: "speed", speed: 10 });
  await sleep(6000);
  await post("/twin/control", { action: "speed", speed: 1 });
  const page = await open(1440, 900, "light");
  await shot(page, "16-light-theme");
  await page.close();
}

if (want("modes")) {
  const page = await open(1440, 900);
  await page.getByRole("radio", { name: "Plan" }).click();
  await sleep(350);
  await scene(page, "17-leaving-mid").catch(() => {});
  await sleep(2000);
  await shot(page, "18-plan-still-works");
  await page.getByRole("radio", { name: "Graph" }).click();
  await sleep(1500);
  await shot(page, "19-graph-still-works");
  await page.getByRole("radio", { name: "3D" }).click();
  await sleep(600);
  await scene(page, "20-entering-mid");
  await page.close();
}

if (want("times")) {
  await post("/home/reset", { preset: "uk-terrace" });
  await post("/twin/control", { action: "scenario", scenario: "light-conflict" });
  await sleep(1500);
  const page = await open(1440, 900);
  const at = async (t, name, warm = 5000) => {
    await post("/twin/control", { action: "seek", t });
    await post("/twin/control", { action: "speed", speed: 20 });
    await post("/twin/control", { action: "play" });
    await sleep(warm);
    await post("/twin/control", { action: "speed", speed: 1 });
    await sleep(4000);
    await scene(page, name);
  };
  await at("06:50", "t1-dawn");
  await at("12:00", "t2-noon");
  await at("17:40", "t3-dusk");
  await post("/twin/control", { action: "scenario", scenario: "light-conflict" });
  await sleep(9000);
  await scene(page, "t4-night-exploded");
  await shot(page, "t4-night-1440");
  await page.getByRole("button", { name: "Explode floors" }).click();
  await sleep(3500);
  await scene(page, "t5-night-stacked");
  await page.close();
  const wide = await open(1920, 1080);
  await shot(wide, "t6-night-1920");
  await wide.close();
}

if (want("replay")) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message.slice(0, 300)}`));
  await page.goto(`${BASE}/?source=replay`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector('[data-tour="home-house"][data-ready="true"]', { timeout: 60000 });
  await sleep(6000);
  await shot(page, "21-replay");
  await page.close();
}

if (want("fps")) {
  await stage("demo-day", "19:30");
  const page = await open(1440, 900);
  const frames = await page.evaluate(() => new Promise((resolve) => {
    let n = 0;
    const t0 = performance.now();
    const tick = () => {
      n += 1;
      if (performance.now() - t0 < 4000) requestAnimationFrame(tick);
      else resolve(n / 4);
    };
    requestAnimationFrame(tick);
  }));
  console.log("rAF per second while playing (SwiftShader, software GL):", frames);
  await page.close();
}

console.log(problems.length ? `PROBLEMS\n${[...new Set(problems)].join("\n")}` : "console clean");
await browser.close();
