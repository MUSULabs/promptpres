"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const { pathToFileURL } = require("node:url");
const { chromium, expect } = require("../../web/node_modules/@playwright/test");

const repo = path.resolve(__dirname, "../..");
const tempRoot = fs.realpathSync(os.tmpdir());
const root = fs.mkdtempSync(path.join(tempRoot, "promptpres-listen-"));
const pageUrl = pathToFileURL(path.join(__dirname, "index.html")).href;

async function save(page, name) {
  const [download] = await Promise.all([page.waitForEvent("download"), page.locator("#export").click()]);
  assert.equal(download.suggestedFilename(), name);
  const target = path.join(root, name);
  await download.saveAs(target);
  return target;
}

async function enterEvent(page, start, end, word) {
  await page.locator("#start").fill(start);
  await page.locator("#end").fill(end);
  await page.locator("#word").selectOption(word);
  await page.locator("#save").click();
}

async function run() {
  const mp4 = path.join(root, "N99_T3_01.mp4");
  const wav = path.join(root, "sample.wav");
  const silent = path.join(root, "N99_T3_03.mp4");
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "color=gray:s=160x90:r=10:d=4",
    "-f", "lavfi", "-i", "sine=f=440:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-movflags", "+faststart", mp4]);
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "4", wav]);
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "color=gray:s=160x90:r=10:d=4",
    "-c:v", "libx264", "-pix_fmt", "yuv420p", silent]);
  const browser = await chromium.launch({ channel: process.env.PROMPTPRES_TEST_BROWSER_CHANNEL || "chrome" });
  try {
    const context = await browser.newContext({ offline: true, acceptDownloads: true, viewport: { width: 390, height: 844 } });
    const page = await context.newPage(), requests = [], errors = [];
    context.on("request", request => { if (/^https?:/.test(request.url())) requests.push(request.url()); });
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(pageUrl);
    await page.locator("#media").setInputFiles(mp4);
    await expect(page.locator("#status")).toContainText("เปิดคลิปแล้ว");
    await expect(page.locator("#clip")).toHaveValue("N99_T3_01");
    await expect(page.locator("#clip")).not.toBeEditable();
    await expect(page.locator("#export")).toBeDisabled();
    await expect(page.locator("#save")).toBeDisabled();
    await page.locator("#reviewer").selectOption("A1");
    await enterEvent(page, "2", "1", "เอ่อ");
    await expect(page.locator("#status")).toContainText("เวลาเริ่มต้องน้อยกว่า");
    await enterEvent(page, "1", "1.3", "เอ่อ");
    await expect(page.locator("#reviewer")).toBeDisabled();
    await enterEvent(page, "1.2", "1.6", "อ่า");
    await expect(page.locator("#status")).toContainText("ซ้อนกับเหตุการณ์");
    await enterEvent(page, "2", "2.3", "อืม");
    await page.getByRole("button", { name: "แก้เหตุการณ์ 1" }).click();
    await enterEvent(page, "1", "1.4", "อ่า");
    await page.getByRole("button", { name: "ลบเหตุการณ์ 2" }).click();
    await page.locator("#complete").check();
    const withFiller = await save(page, "N99_T3_01_A1_gt_events.csv");
    assert.match(fs.readFileSync(withFiller, "utf8"), /N99_T3_01,S3,1,1\.4,อ่า/);

    await page.locator("#media").setInputFiles(wav);
    await expect(page.locator("#status")).toContainText("เปิดคลิปแล้ว");
    await expect(page.locator("#clip")).toHaveValue("");
    await expect(page.locator("#complete")).toBeDisabled();
    await expect(page.locator("#reviewer")).toBeEnabled();
    await page.locator("#clip").fill("N99_T3_02");
    await page.locator("#reviewer").selectOption("A2");
    await expect(page.locator("#export")).toBeDisabled();
    await page.locator("#complete").check();
    await expect(page.locator("#clip")).not.toBeEditable();
    await expect(page.locator("#reviewer")).toBeDisabled();
    const withoutFiller = await save(page, "N99_T3_02_A2_gt_events.csv");
    const script = [
      "import sys", "from pathlib import Path", "from research.s3.data import read_events",
      "assert read_events(Path(sys.argv[1]), ['อ่า'])[0] == {'N99_T3_01': [(1.0, 1.4)]}",
      "assert read_events(Path(sys.argv[2]), ['อ่า'])[0] == {'N99_T3_02': []}",
    ].join("\n");
    execFileSync("python", ["-B", "-c", script, withFiller, withoutFiller], { cwd: repo, stdio: "inherit" });
    await page.locator("#media").setInputFiles(silent);
    await expect(page.locator("#status")).toContainText("ไม่มีแทร็กเสียง");
    await expect(page.locator("#save")).toBeDisabled();
    await expect(page.locator("#complete")).toBeDisabled();
    await expect(page.locator("#export")).toBeDisabled();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    assert.deepEqual(requests, []);
    assert.deepEqual(errors, []);
    await context.close();
    console.log("Offline S3 listener passed: MP4/WAV, event edits, empty review, and current S3 reader.");
  } finally {
    await browser.close();
  }
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
}).finally(() => {
  if (path.dirname(fs.realpathSync(root)) === tempRoot && path.basename(root).startsWith("promptpres-listen-")) {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
