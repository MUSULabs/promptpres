"use strict";
// Screenshots of the labelling app (research/workbench/index.html) for the owner's guide and for checking the
// layout. Every clip is synthetic (an ffmpeg test pattern and tone), so no participant ever appears. Run from the
// repo root:
//     node research/handout_guide/make_screens.cjs
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium, expect } = require("../../web/node_modules/@playwright/test");
const { root, media, raterFolder, pick, fast, A2_JOBS, DRAFTS } = require("../workbench/test.cjs");

async function run() {
  media();
  const folder = raterFolder("A2", A2_JOBS, DRAFTS), small = raterFolder("A3", A2_JOBS, DRAFTS);
  const browser = await chromium.launch({ channel: process.env.PROMPTPRES_TEST_BROWSER_CHANNEL || "chrome" });
  const open = async (page, job) => {
    await page.locator("#toHub").click();
    await page.locator('[data-open="' + job.result + '"]').evaluate(button => button.click());
    await page.waitForFunction(() => document.getElementById("media").readyState >= 2);
  };
  try {
    const context = await browser.newContext({ offline: true, viewport: { width: 1440, height: 900 } });
    await context.addInitScript(() => { window.showDirectoryPicker = async () => window.testRoot; });
    const page = await context.newPage();
    const shot = name => page.screenshot({ path: path.join(__dirname, name) });
    await page.goto(pathToFileURL(path.join(folder, "เริ่มที่นี่.html")).href);
    await shot("home.png");
    await pick(page, folder);
    await expect(page.locator("#hubTitle")).toBeVisible();
    await shot("hub.png");
    // Review: a label changed on the first span, so the green button reads "use the change, next".
    await page.locator("#nextJob").click();
    await page.waitForFunction(() => document.getElementById("media").readyState >= 2);
    await page.keyboard.press("2");
    await shot("review.png");
    // Visual: hands labelled on a 10-second window, the whole clip in the strip below.
    await open(page, A2_JOBS[1]);
    await page.keyboard.press("1");
    for (let k = 0; k < 3; k++) await page.keyboard.press("ArrowRight");
    await page.keyboard.press("2");
    await page.keyboard.press("ArrowRight");
    await page.locator('#zoomBar [data-zoom="10"]').click();
    await shot("visual.png");
    // Listening: two words pressed while playing.
    await open(page, A2_JOBS[2]);
    await fast(page);
    await page.keyboard.press("Space");
    await page.waitForFunction(() => document.getElementById("media").currentTime > 1.5);
    await page.keyboard.press("1");
    await page.waitForFunction(() => document.getElementById("media").currentTime > 4);
    await page.keyboard.press("3");
    await page.keyboard.press("Space");
    await page.locator('[data-pick="0"]').click();
    await shot("listen.png");
    await context.close();
    // A laptop at 150% display scaling: about 1280 x 650 left for the page.
    const laptop = await browser.newContext({ offline: true, viewport: { width: 1280, height: 650 } });
    await laptop.addInitScript(() => { window.showDirectoryPicker = async () => window.testRoot; });
    const view = await laptop.newPage();
    await view.goto(pathToFileURL(path.join(small, "เริ่มที่นี่.html")).href);
    await pick(view, small);
    await view.locator("#nextJob").click();
    await view.waitForFunction(() => document.getElementById("media").readyState >= 2);
    await view.screenshot({ path: path.join(__dirname, "review_small.png") });
    await open(view, A2_JOBS[1]);
    await view.screenshot({ path: path.join(__dirname, "visual_small.png") });
    await laptop.close();
  } finally {
    await browser.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
  console.log("Screenshots written to " + __dirname);
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
