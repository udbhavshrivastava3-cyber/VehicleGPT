// UI smoke test: drives the real VehicleGPT React app in headless Chrome
// against the live backend. Run from frontend/: node ui-smoke.mjs
// Reports PASS/FAIL per scenario and saves screenshots to ui-screens/.

import puppeteer from "puppeteer-core";
import { setTimeout as sleep } from "node:timers/promises";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)));
const SHOTS = path.join(ROOT, "ui-screens");
fs.mkdirSync(SHOTS, { recursive: true });

const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const URL = process.env.UI_URL || "http://localhost:5173/";

let failed = 0;
const results = [];
function check(name, condition, detail = "") {
  const ok = Boolean(condition);
  results.push(`${ok ? "PASS" : "FAIL"}  ${name}${detail && !ok ? ` — ${detail}` : ""}`);
  if (!ok) failed += 1;
  return ok;
}

async function shot(page, name) {
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

async function lastAssistantText(page) {
  return page.evaluate(() => {
    const nodes = document.querySelectorAll(".assistant-bubble");
    const last = nodes[nodes.length - 1];
    return last ? last.textContent : "";
  });
}

async function waitAssistantSettled(page, timeout = 15000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const busy = await page.evaluate(() => {
      const hasTyping = Boolean(document.querySelector(".typing"));
      const sendDisabled = true; // not used as signal
      return hasTyping;
    });
    if (!busy) {
      // also ensure the last assistant bubble has real text
      const text = await lastAssistantText(page);
      if (text && text.trim()) return text;
    }
    await sleep(150);
  }
  return lastAssistantText(page);
}

async function ask(page, question) {
  await page.waitForSelector("#question-input", { visible: true, timeout: 10000 });
  await page.click("#question-input");
  await page.type("#question-input", question, { delay: 5 });
  await page.keyboard.press("Enter");
  return waitAssistantSettled(page);
}

const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: "new",
  args: ["--window-size=1400,920", "--disable-gpu"],
  defaultViewport: { width: 1400, height: 920 },
});

try {
  const page = await browser.newPage();
  await page.goto(URL, { waitUntil: "networkidle2", timeout: 30000 });

  // --- scenario 0: initial render -----------------------------------------
  await page.waitForSelector(".app-shell", { timeout: 10000 });
  await sleep(800); // let stats cards land

  check("app renders", await page.$(".app-shell"));
  check(
    "header present",
    (await page.evaluate(() => document.querySelector(".header-title h1")?.textContent)) ===
      "Vehicle Intelligence Assistant"
  );
  check(
    "backend badge online",
    (await page.evaluate(() => document.querySelector(".connection-badge")?.textContent))?.includes(
      "Backend connected"
    )
  );
  const statValues = await page.evaluate(() =>
    [...document.querySelectorAll(".stat-value")].map((n) => n.textContent)
  );
  check("stats cards populated", statValues.length === 4 && statValues[0] !== "—", statValues?.join("|"));
  await shot(page, "01-initial");
  await page.screenshot({ path: path.join(SHOTS, "01-initial.png") });

  // --- scenario 1: basic question -----------------------------------------
  const answer1 = await ask(page, "What is the average speed?");
  check("basic question answers from DB", /Average recorded speed:\s*5\.26 km\/h/.test(answer1), answer1);
  check("mode tag rule_based", await page.evaluate(() =>
    [...document.querySelectorAll(".meta-tag")].some((n) => n.textContent.includes("rule_based"))
  ));
  check(
    "user bubble echoes question",
    await page.evaluate(() =>
      [...document.querySelectorAll(".user-bubble")].some((n) =>
        n.textContent.includes("What is the average speed?")
      )
    )
  );
  await page.screenshot({ path: path.join(SHOTS, "02-basic-answer.png") });

  // --- scenario 2: comparison ---------------------------------------------
  const answer2 = await ask(page, "Compare the average speeds of vehicles 1 and 2.");
  check("comparison shows both vehicles", /Vehicle 1/.test(answer2) && /Vehicle 2/.test(answer2), answer2);
  check("comparison names the winner", /\+5\.06 km\/h/.test(answer2), answer2);
  await page.screenshot({ path: path.join(SHOTS, "03-comparison.png") });

  // --- scenario 3: follow-up "its" resolves to fastest vehicle -------------
  await ask(page, "Which vehicle was the fastest?");
  const answerFu = await ask(page, "What was its average speed?");
  check("follow-up resolves 'its' to vehicle 269", /Vehicle 269/.test(answerFu), answerFu);
  await page.screenshot({ path: path.join(SHOTS, "04-followup.png") });

  // --- scenario 4: ambiguous follow-up after comparison --------------------
  // New chat resets context; then compare, then ask 'its'
  await page.click(".new-chat-btn");
  await sleep(400);
  await ask(page, "Compare the average speeds of vehicles 1 and 2.");
  const clar = await ask(page, "What was its average speed?");
  check(
    "ambiguous follow-up asks for clarification",
    /Which vehicle do you mean/.test(clar) && /vehicle 1/.test(clar) && /vehicle 2/.test(clar),
    clar
  );
  check("clarification tag shown", await page.evaluate(() =>
    [...document.querySelectorAll(".meta-tag")].some((n) => n.textContent.includes("needs clarification"))
  ));
  await page.screenshot({ path: path.join(SHOTS, "05-clarification.png") });

  // --- scenario 5: unsupported question, no fabricated numbers -------------
  await ask(page, "What is the color of the sky?");
  await shot(page, "06-unsupported");
  check(
    "unsupported question gets honest fallback",
    await page.evaluate(() =>
      [...document.querySelectorAll(".assistant-bubble")].some((n) =>
        n.textContent.includes("cannot answer")
      )
    )
  );

  // --- scenario 6: Enter disabled while sending / char counter -------------
  const counter = await page.evaluate(
    () => document.querySelector(".char-counter")?.textContent || ""
  );
  check("char counter renders", /\d+\/500/.test(counter), counter);

  // --- scenario 7: network failure shows error bubble + retry -------------
  const client = await page.target().createCDPSession();
  await client.send("Network.enable");
  await client.send("Network.setBlockedURLs", { urls: ["*/api/ask*"] });
  const answerNetErr = await ask(page, "What is the minimum speed?");
  await sleep(500);
  check(
    "offline/failed request shows error bubble",
    await page.evaluate(() =>
      [...document.querySelectorAll(".error-bubble")].some((n) => n.textContent.includes("Could not reach"))
    )
  );
  check("retry button appears on error", Boolean(await page.$(".error-bubble .retry-btn")));
  await page.screenshot({ path: path.join(SHOTS, "07-error.png") });

  // unblock network and use retry
  await client.send("Network.setBlockedURLs", { urls: [] });
  await page.click(".error-bubble .retry-btn");
  await page.waitForFunction(
    () =>
      [...document.querySelectorAll(".assistant-bubble")].some((n) =>
        n.textContent.includes("Minimum recorded speed")
      ),
    { timeout: 15000 }
  );
  check(
    "retry recovers and answers from DB",
    await page.evaluate(() =>
      [...document.querySelectorAll(".assistant-bubble")].some((n) =>
        n.textContent.includes("Minimum recorded speed: 0.0 km/h")
      )
    )
  );
  await page.screenshot({ path: path.join(SHOTS, "08-retry-success.png") });

  // --- scenario 8: new chat clears conversation -----------------------------
  await page.click(".new-chat-btn");
  await sleep(400);
  const bubbleCount = await page.evaluate(
    () => document.querySelectorAll(".message-bubble").length
  );
  check("new chat resets to welcome only", bubbleCount === 1, String(bubbleCount));

  // --- scenario 9: recent questions sidebar lived --------------------------
  await ask(page, "How many telemetry records exist?");
  check(
    "recent questions sidebar populated",
    await page.evaluate(() =>
      [...document.querySelectorAll(".recent-item")].some((n) =>
        n.textContent.includes("How many telemetry records exist?")
      )
    )
  );

  // --- scenario 10: vehicle explorer view -----------------------------------
  await page.evaluate(() =>
    [...document.querySelectorAll(".nav-item")].find((n) => n.textContent.includes("Vehicle Data"))?.click()
  );
  await page.waitForSelector(".vehicle-table", { timeout: 10000 });
  const rowCount = await page.evaluate(() => document.querySelectorAll(".vehicle-table tbody tr").length);
  check("vehicle table populated (page of 20)", rowCount === 20, String(rowCount));
  await page.screenshot({ path: path.join(SHOTS, "09-explorer.png") });
  await page.click(".vehicle-link");
  await page.waitForSelector(".detail-grid", { timeout: 10000 });
  check(
    "vehicle detail shows disclaimers",
    (await page.evaluate(() => document.body.textContent)).includes(
      "not real CAN bus / ECU data"
    )
  );
  await page.screenshot({ path: path.join(SHOTS, "10-vehicle-detail.png") });

  // --- scenario 11: mobile layout sanity ------------------------------------
  await page.setViewport({ width: 420, height: 900 });
  await sleep(500);
  await page.screenshot({ path: path.join(SHOTS, "11-mobile.png") });
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2
  );
  check("no horizontal overflow on mobile", !overflow);

  console.log("\n===== UI SMOKE RESULTS =====");
  for (const line of results) console.log(line);
  console.log(`===== ${failed} failure(s) =====`);
} catch (error) {
  results.push(`FAIL  unexpected error — ${error.message}`);
  console.log("\n===== UI SMOKE RESULTS =====");
  for (const line of results) console.log(line);
  console.log(`===== ${failed + 1} failure(s) =====`);
  process.exitCode = 1;
} finally {
  await browser.close();
}
