"use strict";
// The one-page labelling app (research/workbench/index.html) on a synthetic hand-out: an ffmpeg test pattern and a
// tone, never a participant. The folder picker is replaced by an in-memory folder built from the files on disk, so
// every file the app writes into ส่งคืน is read back and then checked by the Python receiver.
// Run from the repo root:  node research/workbench/test.cjs
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const { pathToFileURL } = require("node:url");
const { chromium, expect } = require("../../web/node_modules/@playwright/test");

const repo = path.resolve(__dirname, "../..");
const root = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "promptpres-workbench-"));
const MANUAL = "ANNOTATION_MANUAL_N1_N2_V1.1";
const LENGTH = 12;
const VIDEO = path.join(root, "sample.mp4"), AUDIO = path.join(root, "sample.wav");
const LISTEN = ["D071-0000000000B1", "D071-0000000000B2"], VISUAL = "D071-0000000000A1";

function media() {
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", `testsrc=s=640x360:r=15:d=${LENGTH}`, "-f", "lavfi",
    "-i", `sine=frequency=330:duration=${LENGTH}`, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
    "-movflags", "+faststart", VIDEO]);
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", `sine=frequency=330:duration=${LENGTH}`, AUDIO]);
}

function draft(kind, clip, n, layer, start, end, label, extra = {}) {
  const spec = kind === "auto"
    ? { format: "promptpres-auto-draft-v1", tier: "DRAFT_AUTO", label_source: "model_proposed", check: false }
    : { format: "promptpres-cue-draft-v1", tier: "DRAFT_CUE", label_source: "cue_derived" };
  return { ...spec, annotation_id: `${clip}-${n}`, clip_id: clip, layer, start_s: start, end_s: end, draft_label: label,
    scope: "span", verified: false, flags: [], ...extra };
}

// One rater folder exactly as research.field_handout lays it out.
function raterFolder(rater, jobs, drafts) {
  const folder = path.join(root, "handout", rater);
  fs.mkdirSync(path.join(folder, "ส่งคืน"), { recursive: true });
  for (const job of jobs) {
    fs.mkdirSync(path.dirname(path.join(folder, job.media)), { recursive: true });
    fs.copyFileSync(job.task === "listen" ? AUDIO : VIDEO, path.join(folder, job.media));
    if (job.drafts) {
      fs.writeFileSync(path.join(folder, job.drafts), drafts[job.id].map(row => JSON.stringify(row)).join("\n") + "\n");
    }
  }
  fs.writeFileSync(path.join(folder, "ข้อมูลงาน.json"), JSON.stringify({ format: "promptpres-handout-v1", rater,
    manual_version: MANUAL, due: "17 ธ.ค.", jobs }, null, 1));
  fs.copyFileSync(path.join(__dirname, "index.html"), path.join(folder, "เริ่มที่นี่.html"));
  return folder;
}

const CUE_CLIP = "N99_T1_01", AUTO_CLIP = "N99_T0_01";
const DRAFTS = {
  [CUE_CLIP]: [draft("cue", CUE_CLIP, "n1001", "N1_function", 0, 6, "GESTURE"),
    draft("cue", CUE_CLIP, "n1002", "N1_function", 6, 12, "REST_OR_HOLD", { flags: ["holding_notes"] }),
    draft("cue", CUE_CLIP, "n2001", "N2_direction", 0, 12, "CAMERA_REGION")],
  [AUTO_CLIP]: [draft("auto", AUTO_CLIP, "a1", "N1_function", 0, 6, "GESTURE", { check: true, check_reason: "low_confidence" }),
    draft("auto", AUTO_CLIP, "a2", "N1_function", 6, 12, "REST_OR_HOLD"),
    draft("auto", AUTO_CLIP, "a3", "N2_direction", 0, 12, "CAMERA_REGION")],
};
// The order research.field_handout writes: review, then visual labelling, then listening.
const A2_JOBS = [
  { task: "review", id: CUE_CLIP, draft: "cue", media: `1_ตรวจป้ายร่าง_A2/${CUE_CLIP}.mp4`, drafts: `1_ตรวจป้ายร่าง_A2/${CUE_CLIP}.jsonl`,
    result: `${CUE_CLIP}_A2_cue_reviewed.jsonl`, duration: LENGTH },
  { task: "visual", id: VISUAL, media: `3_ติดป้ายภาพ_A2/ชุด01/clips/${VISUAL}.mp4`, set: "ชุด01", position: 1,
    result: `A2_${VISUAL}.json`, duration: LENGTH },
  ...LISTEN.map(id => ({ task: "listen", id, media: `2_ฟังเสียง_A2/${id}.wav`, result: `${id}_A2_gt_events.csv`, duration: LENGTH })),
];
const A1_JOBS = [{ task: "review", id: AUTO_CLIP, draft: "auto", media: `1_ตรวจป้ายร่าง_A1/${AUTO_CLIP}.mp4`,
  drafts: `1_ตรวจป้ายร่าง_A1/${AUTO_CLIP}.jsonl`, result: `${AUTO_CLIP}_A1_auto_reviewed.jsonl`, duration: LENGTH }];

// The app asks showDirectoryPicker for the folder; here it gets an in-memory copy of a folder on disk.
async function pick(page, folder) {
  await page.evaluate(() => {
    const input = Object.assign(document.createElement("input"), { type: "file", id: "testPick", hidden: true, webkitdirectory: true });
    document.body.append(input);
  });
  await page.locator("#testPick").setInputFiles(folder);
  await page.evaluate(() => {
    const input = document.getElementById("testPick");
    window.testRoot = window.workbench.dirFromFiles([...input.files]);
    input.remove();
  });
  await page.locator("#pick").click();
}
const returned = (page, name) => page.evaluate(async file => {
  const dir = await window.testRoot.getDirectoryHandle("ส่งคืน");
  return (await (await dir.getFileHandle(file)).getFile()).text();
}, name);
async function keep(page, folder, name) {
  const text = await returned(page, name);
  fs.writeFileSync(path.join(folder, "ส่งคืน", name), text);
  return text;
}
const fast = page => page.evaluate(() => { document.getElementById("media").playbackRate = 4; });
const now = page => page.evaluate(() => document.getElementById("media").currentTime);
const mediaReady = page => page.waitForFunction(() => document.getElementById("media").readyState >= 1);
async function playToEnd(page) {
  await fast(page);
  await page.evaluate(() => document.getElementById("media").play());
  await page.waitForFunction(() => document.getElementById("media").ended, null, { timeout: 15000 });
}
// Times on screen read m:ss.s like the player; a bare decimal next to a clock time would mean seconds slipped in.
async function onlyClockTimes(page) {
  const text = await page.locator("body").innerText();
  assert.match(text, /\d+:\d\d\.\d/);
  const bare = text.match(/(?<![\d:.])\d+\.\d+(?![\d×%]| ?วินาที| ?วิ\b)/g) ?? [];
  assert.deepEqual(bare, [], "times must be shown as m:ss.s");
}
async function dragBy(page, selector, dx) {
  const box = await page.locator(selector).boundingBox();
  const x = box.x + box.width / 2, y = box.y + box.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + dx / 2, y, { steps: 3 });
  await page.mouse.move(x + dx, y, { steps: 3 });
  await page.mouse.up();
}
// A track shows the seconds t0..t1 written on it (the timeline is zoomed): seconds to pixels.
async function trackAt(page, selector) {
  const track = page.locator(selector);
  const box = await track.boundingBox();
  const [t0, t1] = await track.evaluate(node => [Number(node.dataset.t0), Number(node.dataset.t1)]);
  return { x: t => box.x + box.width * (t - t0) / (t1 - t0), y: box.y + box.height / 2, px: seconds => box.width * seconds / (t1 - t0) };
}
// The video box sits in the middle of the work column: the gaps on its left and right differ by 2 px at most.
async function videoCentred(page) {
  const [screen, stage] = await page.evaluate(() => ["#screen", ".stage"].map(selector => {
    const box = document.querySelector(selector).getBoundingClientRect();
    return [box.left, box.right];
  }));
  const left = screen[0] - stage[0], right = stage[1] - screen[1];
  assert.ok(Math.abs(left - right) <= 2, `video off centre: left gap ${left}, right gap ${right}`);
  return left;
}
async function inView(page, selector, height) {
  const boxes = await page.locator(selector).evaluateAll(nodes => nodes.map(node => {
    const box = node.getBoundingClientRect();
    return [box.top, box.bottom];
  }));
  assert.ok(boxes.length, selector + " not found");
  for (const [top, bottom] of boxes) assert.ok(top >= 0 && bottom <= height, `${selector} outside the window: ${top}-${bottom}`);
}
const watchErrors = page => {
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", message => message.type() === "error" && errors.push(message.text()));
  return errors;
};
async function context(browser, viewport) {
  const made = await browser.newContext({ offline: true, viewport });
  await made.addInitScript(() => { window.showDirectoryPicker = async () => window.testRoot; });
  return made;
}

async function raterA2(browser, folder) {
  const ctx = await context(browser, { width: 1440, height: 900 });
  const page = await ctx.newPage(), errors = watchErrors(page), side = page.locator("#side");
  const out = {};
  try {
    await page.goto(pathToFileURL(path.join(folder, "เริ่มที่นี่.html")).href);
    await expect(page.locator("#homeTitle")).toHaveText("งานติดป้ายของ A2");
    // An inner folder gets a plain message naming the folder to pick instead.
    await pick(page, path.join(folder, "1_ตรวจป้ายร่าง_A2"));
    await expect(page.locator("#homeNote")).toContainText("ชั้นนอก");
    await pick(page, folder);
    await expect(page.locator("#hubTitle")).toHaveText("งานของ A2");
    await expect(page.locator(".task h2")).toHaveText([/ตรวจป้ายร่าง/, /ติดป้ายภาพ/, /ฟังเสียงเติม/]);
    await expect(page.locator("#hubSummary")).toContainText("0 จาก 4");

    // Job 1: review the drafts on a 10-second window.
    await page.locator("#nextJob").click();
    await expect(side).toContainText("ช่วงที่ 1 / 3");
    await mediaReady(page);
    await onlyClockTimes(page);
    await videoCentred(page);
    await inView(page, "#lanes", 900);
    await expect(page.locator("#zoomBar")).toContainText("แถบเวลาแสดง 0:00.0–0:10.0");
    await expect(page.locator('#lanes [data-track="overview"] .winbox')).toHaveCount(1);
    // Change the label, then Enter: the change is kept and the next span comes up at its start.
    await page.keyboard.press("2");
    await expect(side).toContainText("แก้แล้ว");
    await expect(page.locator('[data-act="accept"]')).toContainText("ใช้ค่าที่แก้ → ถัดไป");
    // Play and pause with the mouse first: Enter still means "this span is done", not "press Play again".
    await page.locator("#play").click();
    await page.locator("#play").click();
    await page.keyboard.press("Enter");
    await expect(side).toContainText("ช่วงที่ 2 / 3");
    assert.ok(Math.abs(await now(page) - 6) < 0.05, "jumped to the next span");
    // A note typed and then the green button clicked goes into the reason, even on a span kept as drafted.
    await page.locator("[data-note]").fill("ตรวจแล้ว ตรงภาพ");
    await page.locator('[data-act="accept"]').click();
    await expect(side).toContainText("ช่วงที่ 3 / 3");
    // The gaze draft covers the whole 12-second clip: its end is past the window, so zoom out to drag it.
    await expect(page.locator("#laneHelp")).toContainText("ยาวกว่าแถบเวลา");
    await expect(page.locator('#lanes [data-drag="r:2|end"]')).toHaveCount(0);
    await page.locator('#zoomBar [data-zoom="0"]').click();
    await expect(page.locator("#zoomBar")).toContainText("แถบเวลาแสดงทั้งคลิป");
    const gazeLane = '#lanes [data-track="N2_direction"]';
    let gaze = await trackAt(page, gazeLane);
    await dragBy(page, '#lanes [data-drag="r:2|end"]', -gaze.px(2.4));
    await expect(side).toContainText("ตรวจแล้ว 3 / 3");
    gaze = await trackAt(page, gazeLane);
    await page.mouse.click(gaze.x(10.6), gaze.y);
    await page.locator('[data-act="add"]').click();
    await expect(side).toContainText("เพิ่มช่วงใหม่ในแถวการมอง");
    await page.keyboard.press("2");
    // Leaving at once still writes the finished clip, and the overview counts it.
    await page.locator("#toHub").click();
    await expect(page.locator("#hubSummary")).toContainText("1 จาก 4");
    out.review = await keep(page, folder, A2_JOBS[0].result);
    const review = out.review.trim().split("\n").map(line => JSON.parse(line));
    assert.deepEqual(review.map(row => row.review_action), ["modified", "accepted", "modified", "added"]);
    assert.equal(review[0].final_label, "REST_OR_HOLD");
    assert.match(review[0].reason, /ภาพเป็น พัก \/ ถือ ไม่ใช่ ท่ามือประกอบการพูด/);
    assert.equal(review[1].reason, "ตรวจแล้ว ตรงภาพ");
    assert.ok(review[2].end_s > 9 && review[2].end_s < 10.2, "dragged end " + review[2].end_s);
    assert.equal(review[2].reason, "เลื่อนขอบเวลาให้ตรงภาพ");
    assert.equal(review[3].final_label, "NOTES");
    assert.ok(Math.abs(review[3].start_s - 10.6) < 0.15);
    // A finished clip warns not to edit after sending; pressing the label a span already has leaves the file alone.
    await page.locator(".task").nth(0).locator("summary").click();
    await page.locator(`[data-open="${A2_JOBS[0].result}"]`).click();
    await expect(side).toContainText("ถ้าส่งไฟล์นี้ให้ผู้ดูแลข้อมูลแล้ว อย่าแก้");
    await page.locator('#lanes [data-hit="r:1"]').click();
    await expect(side).toContainText("ช่วงที่ 2 / 4");
    await page.keyboard.press("2");
    await page.waitForTimeout(700);
    assert.equal(await returned(page, A2_JOBS[0].result), out.review, "an unchanged clip is not written again");

    // Job 2: label hands, then gaze, by pressing the label when the behaviour changes.
    await page.locator("[data-next]").click();
    await expect(page.locator("#workTitle")).toContainText("ติดป้ายภาพ · ชุด01 · คลิป 1");
    await mediaReady(page);
    await videoCentred(page);
    // The first label of a round starts at 0:00.0 even when pressed late.
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("1");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("2");
    await page.keyboard.press("h");
    for (let k = 0; k < 2; k++) await page.keyboard.press("ArrowRight");
    await page.keyboard.press("h");
    await page.locator('[data-act="advance"]').click();
    await expect(page.locator(".stepper .now")).toContainText("รอบ 2 การมอง");
    await page.keyboard.press("1");
    for (let k = 0; k < 3; k++) await page.keyboard.press("ArrowRight");
    await page.keyboard.press("2");
    // A 10-second window around the red line; the whole clip stays in the thin strip below it.
    await page.locator('#zoomBar [data-zoom="10"]').click();
    await expect(page.locator("#zoomBar")).toContainText("แถบเวลาแสดง 0:01.0–0:11.0");
    await inView(page, "#lanes", 900);
    gaze = await trackAt(page, gazeLane);
    await dragBy(page, '[data-drag="pt:N2_direction:1|point"]', -gaze.px(1));
    // A click on the strip jumps there and the window follows.
    const strip = await trackAt(page, '#lanes [data-track="overview"]');
    await page.mouse.click(strip.x(11.5), strip.y);
    await page.waitForFunction(() => Math.abs(document.getElementById("media").currentTime - 11.5) < 0.3);
    await expect(page.locator("#zoomBar")).toContainText("แถบเวลาแสดง 0:02.0–0:12.0");
    await onlyClockTimes(page);
    await page.locator('[data-act="advance"]').click();
    await expect(page.locator("#saveState")).toContainText("บันทึกลง ส่งคืน แล้ว");
    out.visual = await keep(page, folder, A2_JOBS[1].result);
    const keylog = JSON.parse(out.visual);
    assert.equal(keylog.annotator_id, "A2");
    assert.deepEqual(keylog.layers.N1_function.map(p => [p.t, p.label]), [[0, "GESTURE"], [4, "REST_OR_HOLD"]]);
    assert.deepEqual(keylog.holding_notes, [[4, 8]]);
    assert.equal(keylog.layers.N2_direction[0].t, 0);
    assert.equal(keylog.layers.N2_direction[1].label, "NOTES");
    assert.ok(Math.abs(keylog.layers.N2_direction[1].t - 5) < 0.25, "boundary dragged " + keylog.layers.N2_direction[1].t);

    // Job 3: listen at half speed. A word key while playing starts the span 0.3 s of the rater's time before the
    // press, which is 0.15 s of the clip at 0.5x.
    await page.locator("[data-next]").click();
    await expect(page.locator("#workTitle")).toContainText("ฟังเสียงเติม · เสียง 1");
    await mediaReady(page);
    await expect(page.locator("#zoomBar")).toBeHidden();
    await expect(page.locator('[data-act="finish"]')).toBeDisabled();
    await page.locator('[data-rate="0.5"]').click();
    await page.keyboard.press("Space");
    await page.waitForFunction(() => document.getElementById("media").currentTime > 2);
    await expect(page.locator("#listenMeter")).not.toContainText("ฟังแล้ว 0%");
    const pressed = await page.evaluate(() => {
      const t = document.getElementById("media").currentTime;
      document.body.dispatchEvent(new KeyboardEvent("keydown", { code: "Digit2", key: "2", bubbles: true }));
      return t;
    });
    await fast(page);
    await page.waitForFunction(() => document.getElementById("media").ended, null, { timeout: 15000 });
    await page.locator('[data-rate="1"]').click();
    const storeKey = "promptpres-listen:A2:" + LISTEN[0];
    const stored = () => page.evaluate(key => JSON.parse(localStorage.getItem(key)), storeKey);
    let event = (await stored()).events[0];
    assert.equal(event.word, "อ่า");
    assert.ok(Math.abs(event.start - (pressed - 0.15)) < 0.06, `start ${event.start} pressed ${pressed}`);
    assert.ok(Math.abs(event.end - event.start - 0.4) < 0.002);
    await page.locator('[data-pick="0"]').click();
    await page.keyboard.press("u");
    await dragBy(page, '#zoomView [data-drag="ev:0|end"]', 60);
    event = (await stored()).events[0];
    assert.equal(event.unsure, true);
    assert.ok(event.end - event.start > 0.45, "edge dragged " + (event.end - event.start));
    await onlyClockTimes(page);
    await page.locator('[data-act="finish"]').click();
    await expect(page.locator("#saveState")).toContainText("บันทึกลง ส่งคืน แล้ว");
    out.listen1 = await keep(page, folder, A2_JOBS[2].result);
    assert.match(out.listen1, /^﻿?clip_id,criterion,start_s,end_s,label,unsure\r\n/);
    assert.match(out.listen1, new RegExp(LISTEN[0] + ",S3,[\\d.]+,[\\d.]+,อ่า,true"));
    await page.locator("[data-next]").click();
    await expect(page.locator("#workTitle")).toContainText("เสียง 2");
    await mediaReady(page);
    await playToEnd(page);
    await page.locator('[data-act="finish"]').click();
    await expect(page.locator("#saveState")).toContainText("บันทึกลง ส่งคืน แล้ว");
    out.listen2 = await keep(page, folder, A2_JOBS[3].result);
    assert.match(out.listen2, new RegExp(LISTEN[1] + ",S3,,,ฟังทั้งคลิปแล้วไม่พบเสียงเติม,false"));

    // Every job done: the overview says so and tells the rater to copy ส่งคืน.
    await page.locator("#toHub").click();
    await expect(page.locator("#hubDone")).toBeVisible();
    await expect(page.locator("#hubSummary")).toContainText("4 จาก 4");
    // Progress is read from ส่งคืน, so a fresh browser counts it too, even when the folder one level up is picked.
    const fresh = await context(browser);
    const other = await fresh.newPage();
    await other.goto(pathToFileURL(path.join(folder, "เริ่มที่นี่.html")).href);
    await pick(other, path.dirname(folder));
    await expect(other.locator("#hubSummary")).toContainText("4 จาก 4");
    await fresh.close();
    // Nothing in the app names which take a blind job comes from.
    const source = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
    for (const word of ["blind", "T0", "อิสระ"]) assert.ok(!source.includes(word), "app source contains " + word);
    assert.deepEqual(errors, []);
  } finally {
    await ctx.close();
  }
  return out;
}

// The owner's machine-proposed drafts: flagged spans first, 90% watched before deciding, Enter keeps an edit,
// "unsure" before a decision, accept-all skips overlaps, and work in progress survives a reload.
async function raterA1(browser, folder) {
  const ctx = await context(browser, { width: 1360, height: 900 });
  const page = await ctx.newPage(), errors = watchErrors(page), side = page.locator("#side");
  const hands = '#lanes [data-track="N1_function"]';
  const open = async () => {
    await page.goto(pathToFileURL(path.join(folder, "เริ่มที่นี่.html")).href);
    await pick(page, folder);
    await page.locator("#nextJob").click();
    await mediaReady(page);
  };
  try {
    await open();
    await expect(side).toContainText("ช่วงที่ 1 / 3");
    await expect(page.locator('[data-act="all"]')).toBeDisabled();
    await page.keyboard.press("Enter");
    await expect(page.locator("#flash")).toContainText("อย่างน้อย 90%");
    await playToEnd(page);
    await page.locator('#lanes [data-hit="r:0"]').click();
    await dragBy(page, '#lanes [data-drag="r:0|end"]', (await trackAt(page, hands)).px(2));
    await expect(side).toContainText("ตรวจแล้ว 1 / 3");
    await expect(side).toContainText("ช่วงที่ 1 / 3");
    await page.keyboard.press("Enter");
    await expect(side).toContainText("ช่วงที่ 2 / 3");
    await page.locator('[data-act="all"]').click();
    await expect(page.locator("#flash")).toContainText("ยืนยันแล้ว 1 ช่วง · ข้าม 1 ช่วง");
    await expect(side).toContainText("ตรวจแล้ว 2 / 3");
    await open();
    await expect(side).toContainText("ตรวจแล้ว 2 / 3");
    await expect(side).toContainText("ช่วงที่ 2 / 3");
    await page.keyboard.press("a");
    await expect(page.locator('[data-act="ambiguous"]')).toHaveAttribute("aria-pressed", "true");
    await expect(side).toContainText("ยังไม่ตรวจ");
    await dragBy(page, '#lanes [data-drag="r:1|start"]', (await trackAt(page, hands)).px(2.2));
    await expect(page.locator("#saveState")).toContainText("บันทึกลง ส่งคืน แล้ว");
    await page.locator('#lanes [data-hit="r:0"]').click();
    await page.keyboard.press("a");
    await page.waitForTimeout(400);
    const text = await keep(page, folder, A1_JOBS[0].result);
    const rows = text.trim().split("\n").map(line => JSON.parse(line));
    assert.deepEqual(rows.map(row => row.review_action), ["modified", "modified", "accepted"]);
    assert.ok(Math.abs(rows[0].end_s - 8) < 0.15, "Enter kept the dragged end " + rows[0].end_s);
    assert.equal(rows[0].ambiguous, true);
    assert.equal(rows[1].ambiguous, true, "unsure pressed before deciding goes with the decision");
    assert.ok(rows[1].start_s >= rows[0].end_s);
    assert.deepEqual(errors, []);
    return text;
  } finally {
    await ctx.close();
  }
}

// A laptop at 150% display scaling leaves about 1280 x 650: the label buttons and the main button fit, the video
// stays in the middle, and a warning shows at the bottom of the window.
async function smallScreen(browser, folder) {
  const height = 650, ctx = await context(browser, { width: 1280, height });
  const page = await ctx.newPage(), errors = watchErrors(page), side = page.locator("#side");
  try {
    await page.goto(pathToFileURL(path.join(folder, "เริ่มที่นี่.html")).href);
    await pick(page, folder);
    await page.locator("#nextJob").click();
    await expect(side).toContainText("ช่วงที่ 1 / 3");
    await mediaReady(page);
    await videoCentred(page);
    await inView(page, "#side .lab", height);
    await inView(page, '[data-act="accept"]', height);
    await inView(page, "#lanes", height);
    await page.keyboard.press("Enter");
    await expect(side).toContainText("ช่วงที่ 2 / 3");
    for (let k = 0; k < 2; k++) await page.keyboard.press("ArrowLeft");
    await page.locator('[data-act="add"]').click();
    await page.keyboard.press("1");
    await expect(page.locator("#flash")).toContainText("ทับช่วงอื่น");
    await inView(page, "#flash", height);
    await page.keyboard.press("Escape");
    await page.locator("#toHub").click();
    await page.locator(".task").nth(1).locator("summary").click();
    await page.locator(`[data-open="${A2_JOBS[1].result}"]`).click();
    await expect(page.locator(".stepper .now")).toContainText("รอบ 1 มือ");
    await mediaReady(page);
    await videoCentred(page);
    await inView(page, "#side .lab", height);
    await inView(page, '[data-act="advance"]', height);
    await inView(page, "#lanes", height);
    assert.deepEqual(errors, []);
  } finally {
    await ctx.close();
  }
}

// The files the app wrote go through the same checks as research.field_returns.receive_all.
function receiverAccepts(out, a1) {
  const files = { a2: path.join(root, "handout", "A2", "ส่งคืน"), a1: path.join(root, "handout", "A1", "ส่งคืน") };
  const check = path.join(root, "check.py");
  fs.writeFileSync(check, `
import json, sys
from pathlib import Path
from research import field_returns
from research.model.d071 import _review_spans
a2, a1, manual = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
drafts = json.loads(sys.argv[4])
read = lambda folder, name: (folder / name).read_bytes().decode("utf-8-sig")
def rows(text): return [json.loads(line) for line in text.splitlines() if line.strip()]
_review_spans(rows(read(a2, "${A2_JOBS[0].result}")), drafts["${CUE_CLIP}"], "${CUE_CLIP}", ${LENGTH}, manual)
_review_spans(rows(read(a1, "${A1_JOBS[0].result}")), drafts["${AUTO_CLIP}"], "${AUTO_CLIP}", ${LENGTH}, manual, kind="auto")
for blind in ${JSON.stringify(LISTEN)}:
    job = {"blind": blind, "source": "N99_T3_01", "duration": ${LENGTH}}
    got = field_returns.audio_records(job, read(a2, f"{blind}_A2_gt_events.csv"))
    assert all(row["unsure"] in {"true", "false"} for row in got), got
name = "A2_${VISUAL}.json"
job = {"file": name, "blind": "${VISUAL}", "manual_version": manual, "duration": ${LENGTH}}
manifest = {"${VISUAL}": {"masked_media_duration_s": ${LENGTH}, "source_offset_s": 0, "source_end_s": ${LENGTH}}}
assert field_returns.visual_records(job, read(a2, name), manifest)
print("receiver accepts every file")
`);
  const output = execFileSync("python", [check, files.a2, files.a1, MANUAL, JSON.stringify(DRAFTS)],
    { cwd: repo, env: { ...process.env, PYTHONPATH: repo, PYTHONIOENCODING: "utf-8" }, encoding: "utf8" });
  assert.match(output, /receiver accepts every file/);
  assert.ok(out && a1);
}

async function run() {
  media();
  const a2 = raterFolder("A2", A2_JOBS, DRAFTS), a1 = raterFolder("A1", A1_JOBS, DRAFTS), a3 = raterFolder("A3", A2_JOBS, DRAFTS);
  const browser = await chromium.launch({ channel: process.env.PROMPTPRES_TEST_BROWSER_CHANNEL || "chrome",
    args: ["--autoplay-policy=no-user-gesture-required"] });
  try {
    const out = await raterA2(browser, a2);
    const owner = await raterA1(browser, a1);
    await smallScreen(browser, a3);
    receiverAccepts(out, owner);
  } finally {
    await browser.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
  console.log("workbench: home, overview, review (cue and auto), visual and listen jobs, small screen pass; receiver accepts the files");
}

// research/handout_guide/make_screens.cjs builds the same synthetic folders for its screenshots.
module.exports = { root, media, raterFolder, pick, fast, A2_JOBS, A1_JOBS, DRAFTS, LENGTH };
if (require.main === module) {
  run().catch(error => {
    console.error(error);
    process.exitCode = 1;
  });
}
