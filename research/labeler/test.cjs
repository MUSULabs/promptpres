"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const { pathToFileURL } = require("node:url");
const { chromium, expect } = require("../../web/node_modules/@playwright/test");

const repo = path.resolve(__dirname, "../..");
const pageUrl = pathToFileURL(path.join(__dirname, "index.html")).href;
const tempRoot = fs.realpathSync(os.tmpdir());
const root = fs.mkdtempSync(path.join(tempRoot, "promptpres-labeler-"));
const kit = path.join(root, "A2");
const clips = ["ZZ00-03", "ZZ00-02", "ZZ00-01", ...Array.from({ length: 12 }, (_, i) =>
  "ZZ00-" + String(i + 4).padStart(2, "0"))];

function makeKit() {
  fs.mkdirSync(path.join(kit, "clips"), { recursive: true });
  fs.mkdirSync(path.join(kit, "practice"));
  const practice = path.join(kit, "practice", "PRACTICE-01.mp4");
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "color=0x556477:s=320x180:r=10:d=8",
    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", practice]);
  clips.forEach(id => fs.copyFileSync(practice, path.join(kit, "clips", id + ".mp4")));
  const rows = clips.map((id, i) => (i + 1) + "," + id + ',"บันทึก, ทดสอบ"');
  fs.writeFileSync(path.join(kit, "A2_order_and_time.csv"), "\uFEFFลำดับ,คลิป,หมายเหตุ\r\n" + rows.join("\r\n"));
}

async function openKit(page, index) {
  await page.goto(pageUrl);
  await page.locator("#folder").setInputFiles(kit);
  await clipReady(page, index);
}

async function clipReady(page, index) {
  await expect(page.locator("#clipName")).toContainText(clips[index]);
  await expect(page.locator("#play")).toBeEnabled();
}

async function seek(page, time) {
  await page.locator("#seek").evaluate((slider, value) => {
    slider.value = value;
    slider.dispatchEvent(new Event("input"));
  }, time);
  await page.waitForFunction(() => !document.querySelector("video").seeking);
}

async function saveDownload(page, action, name) {
  const [download] = await Promise.all([page.waitForEvent("download"), action()]);
  assert.equal(download.suggestedFilename(), name);
  const filename = path.join(root, name);
  await download.saveAs(filename);
  return filename;
}

async function finishClip(page) {
  await page.keyboard.press("2");
  await expect(page.locator("#current")).toContainText("พัก");
  await page.locator("#advance").click();
  await expect(page.locator("#round")).toContainText("การมอง");
  await page.locator(".label-button").first().click();
  await page.locator("#advance").click();
}

async function checkSupplementalBatch(browser) {
  const folder = path.join(root, "A2_batch2");
  const ids = Array.from({ length: 15 }, (_, i) => "SV01-" + String(i + 16).padStart(2, "0"));
  fs.mkdirSync(path.join(folder, "clips"), { recursive: true });
  fs.mkdirSync(path.join(folder, "practice"));
  const sample = path.join(kit, "practice", "PRACTICE-01.mp4");
  fs.copyFileSync(sample, path.join(folder, "practice", "PRACTICE-01.mp4"));
  ids.forEach(id => fs.copyFileSync(sample, path.join(folder, "clips", id + ".mp4")));
  fs.writeFileSync(path.join(folder, "A2_order_and_time.csv"),
    "\uFEFFลำดับ,คลิป,หมายเหตุ\r\n" + ids.map((id, i) => (i + 1) + "," + id + ",").join("\r\n"));
  const context = await browser.newContext({ offline: true, acceptDownloads: true });
  try {
    const page = await context.newPage();
    await page.goto(pageUrl);
    await page.locator("#folder").setInputFiles(folder);
    for (const id of ids) {
      await expect(page.locator("#clipName")).toContainText(id);
      await expect(page.locator("#play")).toBeEnabled();
      await finishClip(page);
    }
    const archive = await saveDownload(page, () => page.locator("#exportKit").click(), "A2_batch2_SC02_N1N2.zip");
    const verifyNames = "import sys; from zipfile import ZipFile; "
      + "assert ZipFile(sys.argv[1]).namelist() == [f'A2_{item}.json' for item in sys.argv[2:]]";
    execFileSync("python", ["-B", "-c", verifyNames, archive, ...ids], { cwd: repo, stdio: "inherit" });
  } finally {
    await context.close();
  }
}

async function checkHandoutSets(browser) {
  // The hand-out gives 3_ติดป้ายภาพ_A2/ชุด01, ชุด02 ...; picking the parent folder must work and offer each set.
  const parent = path.join(root, "3_ติดป้ายภาพ_A2");
  const sample = path.join(kit, "practice", "PRACTICE-01.mp4");
  const sets = { "ชุด01": ["D071-AAAAAAAAAAA1", "D071-AAAAAAAAAAA2"], "ชุด02": ["D071-BBBBBBBBBBB1"] };
  for (const [name, ids] of Object.entries(sets)) {
    fs.mkdirSync(path.join(parent, name, "clips"), { recursive: true });
    ids.forEach(id => fs.copyFileSync(sample, path.join(parent, name, "clips", id + ".mp4")));
    fs.writeFileSync(path.join(parent, name, "A2_order_and_time.csv"),
      "\uFEFFลำดับ,คลิป\r\n" + ids.map((id, i) => (i + 1) + "," + id).join("\r\n"));
  }
  const context = await browser.newContext({ offline: true });
  try {
    const page = await context.newPage();
    await page.goto(pageUrl);
    await page.locator("#folder").setInputFiles(parent);
    await expect(page.locator("#setNav")).toBeVisible();
    await expect(page.locator("#clipName")).toContainText("D071-AAAAAAAAAAA1");
    await page.locator("#setPicker").selectOption({ label: "ชุด02" });
    await expect(page.locator("#clipName")).toContainText("D071-BBBBBBBBBBB1");
    await expect(page.locator("#progress")).toContainText("จาก 1");
    // One set picked directly still opens without the set picker.
    await page.goto(pageUrl);
    await page.locator("#folder").setInputFiles(path.join(parent, "ชุด01"));
    await expect(page.locator("#clipName")).toContainText("D071-AAAAAAAAAAA1");
    await expect(page.locator("#setNav")).toBeHidden();
  } finally {
    await context.close();
  }
}

async function checkCueReview(browser) {
  const clip = "N99_T3_01";
  const videoPath = path.join(root, clip + ".mp4"), draftPath = path.join(root, "synthetic_cues.jsonl");
  fs.copyFileSync(path.join(kit, "practice", "PRACTICE-01.mp4"), videoPath);
  const labels = [
    ["SPEECH", 0.5, 2, "span"], ["FILLER", 2.5, 4, "contains"], ["CONFUSER", 4.5, 6, "contains"],
  ].map(([draftLabel, start, end, scope], i) => ({
    format: "promptpres-cue-draft-v1", annotation_id: clip + "-s30" + (i + 1), clip_id: clip,
    layer: "S3_voice", start_s: start, end_s: end, draft_label: draftLabel, scope,
    tier: "DRAFT_CUE", label_source: "cue_derived", verified: false, flags: [],
  }));
  labels.push(
    { ...labels[0], annotation_id: clip + "-n1001", layer: "N1_function",
      draft_label: "REST_OR_HOLD", flags: ["holding_notes"] },
    { ...labels[0], annotation_id: clip + "-n1002", layer: "N1_function", start_s: 2, end_s: 3,
      draft_label: "GESTURE", flags: ["holding_notes"] },
  );
  fs.writeFileSync(draftPath, labels.map(row => JSON.stringify(row)).join("\n"));
  const context = await browser.newContext({ offline: true, acceptDownloads: true, viewport: { width: 390, height: 844 } });
  const errors = [], requests = [];
  context.on("request", request => { if (/^https?:/.test(request.url())) requests.push(request.url()); });
  try {
    const page = await context.newPage();
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(pageUrl);
    await page.locator("#openCueReview").click();
    await page.locator("#cuePairs summary").click();
    await page.locator("#cueMedia").setInputFiles(path.join(kit, "practice", "PRACTICE-01.mp4"));
    await page.locator("#cueDrafts").setInputFiles(draftPath);
    await page.locator("#cueLoad").click();
    await expect(page.locator("#cueStatus")).toContainText("ชื่อวิดีโอต้องเป็นรหัสเทก");
    await page.locator("#cueMedia").setInputFiles(videoPath);
    await page.locator("#cueLoad").click();
    await expect(page.locator("#cueWork")).toBeVisible();
    await expect(page.locator("#cueExport")).toBeDisabled();
    await page.locator("#cueReviewer").selectOption("A1");
    await page.locator("#cueApply").click();
    await page.locator("#cueEntry").selectOption("1");
    await expect(page.locator('#cueAction option[value="accepted"]')).toHaveCount(0);
    await page.locator("#cueReason").fill("ได้ยินเสียงเติมสั้นกว่าช่วงคำสั่ง");
    await page.locator("#cueApply").click();
    await expect(page.locator("#cueStatus")).toContainText("ระบุป้ายและเวลา");
    await page.locator("#cueStart").fill("3");
    await page.locator("#cueEnd").fill("3.2");
    await page.locator("#cueApply").click();
    await page.locator("#cueEntry").selectOption("2");
    await page.locator("#cueAction").selectOption("rejected");
    await page.locator("#cueReason").fill("ไม่พบพฤติกรรมที่ระบุ");
    await page.locator("#cueApply").click();
    await page.locator("#cueEntry").selectOption("3");
    await expect(page.locator("#cueHolding")).toBeChecked();
    await expect(page.locator("#cueHolding")).toBeDisabled();
    await page.locator("#cueApply").click();
    await page.locator("#cueEntry").selectOption("4");
    await page.locator("#cueAction").selectOption("modified");
    await page.locator("#cueReason").fill("มือว่างทั้งสองข้าง");
    await page.locator("#cueApply").click();
    await expect(page.locator("#cueStatus")).toContainText("ผลตรวจยังตรงกับคำสั่งเดิม");
    await page.locator("#cueHolding").uncheck();
    await page.locator("#cueApply").click();
    await page.locator("#cueEntry").selectOption("new");
    await page.locator("#cueLayer").selectOption("S3_voice");
    await expect(page.locator("#cueHolding")).toBeHidden();
    await page.locator("#cueLabel").selectOption("FILLER");
    await page.locator("#cueStart").fill("6.5");
    await page.locator("#cueEnd").fill("6.9");
    await page.locator("#cueReason").fill("พบเสียงเติมเพิ่ม");
    await page.locator("#cueApply").click();
    const result = await saveDownload(page, () => page.locator("#cueExport").click(), clip + "_A1_cue_reviewed.jsonl");
    const rows = fs.readFileSync(result, "utf8").trim().split("\n").map(line => JSON.parse(line));
    assert.deepEqual(rows.map(row => row.review_action), ["accepted", "modified", "rejected", "accepted", "modified", "added"]);
    assert.deepEqual(rows.slice(0, 5).map(row => row.original_draft), labels);
    assert.deepEqual([rows[1].start_s, rows[1].end_s, rows[1].final_label], [3, 3.2, "FILLER"]);
    assert.equal(rows[2].final_label, null);
    assert.deepEqual(rows.map(row => row.final_flags), [[], [], [], ["holding_notes"], [], []]);
    assert.deepEqual([rows[4].start_s, rows[4].end_s, rows[4].final_label], [2, 3, "GESTURE"]);
    assert.equal(rows[5].label_source, "manual");
    assert.ok(rows.every(row => row.tier === "CUE_REVIEWED" && row.reviewer_id === "A1" && row.verified));
    const overflow = await page.locator("#cueReview").evaluate(node => {
      const right = node.getBoundingClientRect().left + node.clientWidth;
      return [...node.querySelectorAll("label, input, select, button")].filter(el => el.getBoundingClientRect().right > right)
        .map(el => el.id || el.textContent.trim());
    });
    assert.deepEqual(overflow, []);
    assert.equal(await page.locator("#cueReview").evaluate(node => node.scrollWidth > node.clientWidth), false);
    assert.deepEqual(errors, []);
    assert.deepEqual(requests, []);
  } finally {
    await context.close();
  }
}

async function checkCueBulkAccept(browser) {
  // D-081: a cue review accepts watched hand and gaze spans in one click, with the record of a one-by-one accept.
  const clip = "N99_T1_01";
  const videoPath = path.join(root, clip + ".mp4"), draftPath = path.join(root, "synthetic_t1_cues.jsonl");
  fs.copyFileSync(path.join(kit, "practice", "PRACTICE-01.mp4"), videoPath);
  const base = { format: "promptpres-cue-draft-v1", clip_id: clip, layer: "N1_function", scope: "span",
    tier: "DRAFT_CUE", label_source: "cue_derived", verified: false };
  const drafts = [
    { ...base, annotation_id: clip + "-n1001", start_s: 0, end_s: 3, draft_label: "GESTURE", flags: ["holding_notes"] },
    { ...base, annotation_id: clip + "-n1002", start_s: 3, end_s: 6, draft_label: "REST_OR_HOLD", flags: [] },
    { ...base, annotation_id: clip + "-n1003", start_s: 6, end_s: 8, draft_label: "GESTURE", flags: [] },
  ];
  fs.writeFileSync(draftPath, drafts.map(row => JSON.stringify(row)).join("\n"));
  const context = await browser.newContext({ offline: true, acceptDownloads: true, viewport: { width: 390, height: 844 } });
  const errors = [];
  try {
    const page = await context.newPage();
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(pageUrl);
    await page.locator("#openCueReview").click();
    await page.locator("#cuePairs summary").click();
    await page.locator("#cueMedia").setInputFiles(videoPath);
    await page.locator("#cueDrafts").setInputFiles(draftPath);
    await page.locator("#cueLoad").click();
    await expect(page.locator("#cueWork")).toBeVisible();
    await expect(page.locator("#cueNextCheck")).toBeHidden();
    await expect(page.locator("#cueAcceptWatched")).toHaveText("ยืนยันทุกช่วงที่ดูวิดีโอครบแล้ว");
    await expect(page.locator("#cueAcceptWatched")).toBeDisabled();
    await page.locator("#cueReviewer").selectOption("A2");
    // An added span inside the second cue: the bulk accept must leave that cue for one-by-one review.
    await page.locator("#cueEntry").selectOption("new");
    await page.locator("#cueLabel").selectOption("GESTURE");
    await page.locator("#cueStart").fill("4");
    await page.locator("#cueEnd").fill("5");
    await page.locator("#cueReason").fill("ยกมือสั้น ๆ กลางช่วงพัก");
    await page.locator("#cueApply").click();
    await page.locator("#cueVideo").evaluate(player => {
      player.muted = true;
      player.playbackRate = 4;
      return player.play();
    });
    await page.waitForFunction(() => document.querySelector("#cueVideo").ended, null, { timeout: 15000 });
    await expect(page.locator("#cueAcceptWatched")).toBeEnabled();
    await page.locator("#cueAcceptWatched").click();
    await expect(page.locator("#cueStatus")).toContainText("มีผลตรวจ 3/4 ช่วง");
    await expect(page.locator("#cueStatus")).toContainText("ยืนยันไม่ได้ 1 ช่วง");
    await expect(page.locator("#cueExport")).toBeDisabled();
    await page.locator("#cueEntry").selectOption("1");
    await page.locator("#cueAction").selectOption("modified");
    await page.locator("#cueStart").fill("3");
    await page.locator("#cueEnd").fill("4");
    await page.locator("#cueReason").fill("พักมือก่อนยกมือ");
    await page.locator("#cueApply").click();
    const result = await saveDownload(page, () => page.locator("#cueExport").click(), clip + "_A2_cue_reviewed.jsonl");
    const rows = fs.readFileSync(result, "utf8").trim().split("\n").map(line => JSON.parse(line));
    assert.deepEqual(rows.map(row => row.review_action), ["accepted", "modified", "accepted", "added"]);
    assert.deepEqual(rows.map(row => row.final_flags), [["holding_notes"], [], [], []]);
    assert.ok(rows.every(row => row.tier === "CUE_REVIEWED" && row.verified && !("ambiguous" in row)));
    const verify = "import json, sys; from research.model.d071 import _review_spans; "
      + "rows = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]; "
      + "drafts = [json.loads(l) for l in open(sys.argv[2], encoding='utf-8')]; "
      + "spans = _review_spans(rows, drafts, sys.argv[3], 8.0, rows[0]['manual_version']); "
      + "assert [(s['start_s'], s['end_s'], s['final_label']) for s in spans['N1_function']] == "
      + "[(0, 3, 'GESTURE'), (3, 4, 'REST_OR_HOLD'), (4, 5, 'GESTURE'), (6, 8, 'GESTURE')], spans";
    execFileSync("python", ["-B", "-c", verify, result, draftPath, clip], { cwd: repo, stdio: "inherit" });
    assert.deepEqual(errors, []);
  } finally {
    await context.close();
  }
}

async function checkAutoReview(browser) {
  const clip = "SV99-01";
  const videoPath = path.join(root, clip + ".mp4"), draftPath = path.join(root, "synthetic_auto.jsonl");
  fs.copyFileSync(path.join(kit, "practice", "PRACTICE-01.mp4"), videoPath);
  const base = { format: "promptpres-auto-draft-v1", clip_id: clip, scope: "span", flags: [], tier: "DRAFT_AUTO",
    label_source: "model_proposed", verified: false, proposer_version: "test", proposer_sha256: "0".repeat(64) };
  const drafts = [
    { ...base, annotation_id: clip + "-a1001", layer: "N1_function", start_s: 0, end_s: 4, draft_label: "GESTURE",
      confidence: 0.95, check: false, check_reason: null },
    { ...base, annotation_id: clip + "-a1002", layer: "N1_function", start_s: 4, end_s: 8,
      draft_label: "ADAPTOR_MANIPULATION", confidence: 0.6, check: true, check_reason: "rare_class" },
    { ...base, annotation_id: clip + "-a2001", layer: "N2_direction", start_s: 0, end_s: 8, draft_label: "CAMERA_REGION",
      confidence: 0.9, check: false, check_reason: null },
  ];
  fs.writeFileSync(draftPath, drafts.map(row => JSON.stringify(row)).join("\n"));
  const context = await browser.newContext({ offline: true, acceptDownloads: true, viewport: { width: 390, height: 844 } });
  const errors = [];
  try {
    const page = await context.newPage();
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(pageUrl);
    await page.locator("#openCueReview").click();
    await page.locator("#cuePairs summary").click();
    await page.locator("#cueMedia").setInputFiles(path.join(kit, "practice", "PRACTICE-01.mp4"));
    await page.locator("#cueDrafts").setInputFiles(draftPath);
    await page.locator("#cueLoad").click();
    await expect(page.locator("#cueStatus")).toContainText("SV01-01.mp4");
    await page.locator("#cueMedia").setInputFiles(videoPath);
    await page.locator("#cueLoad").click();
    await expect(page.locator("#cueWork")).toBeVisible();
    await expect(page.locator('#cueLayer option[value="S3_voice"]')).toHaveCount(0);
    await page.locator("#cueReviewer").selectOption("A1");
    await expect(page.locator("#cueAcceptWatched")).toBeDisabled();
    await page.locator("#cueApply").click();
    await expect(page.locator("#cueStatus")).toContainText("เล่นวิดีโอช่วงนี้ให้ครบ");
    // Rejecting a proposal also needs the time watched.
    await page.locator("#cueAction").selectOption("rejected");
    await page.locator("#cueReason").fill("ไม่เห็นมือ");
    await page.locator("#cueApply").click();
    await expect(page.locator("#cueStatus")).toContainText("เล่นวิดีโอช่วงนี้ให้ครบ");
    await page.locator("#cueVideo").evaluate(player => {
      player.muted = true;
      player.playbackRate = 4;
      return player.play();
    });
    await page.waitForFunction(() => document.querySelector("#cueVideo").ended, null, { timeout: 15000 });
    // An added span inside a calm proposal: the bulk accept must leave that proposal for one-by-one review.
    await page.locator("#cueEntry").selectOption("new");
    await page.locator("#cueLayer").selectOption("N2_direction");
    await page.locator("#cueLabel").selectOption("NOTES");
    await page.locator("#cueStart").fill("1");
    await page.locator("#cueEnd").fill("2");
    await page.locator("#cueReason").fill("ก้มอ่านกระดาษ");
    await page.locator("#cueApply").click();
    await page.locator("#cueAcceptWatched").click();
    await expect(page.locator("#cueStatus")).toContainText("ช่วง ⚑ ที่ยังไม่ตรวจ 1");
    await expect(page.locator("#cueStatus")).toContainText("ยืนยันไม่ได้ 1 ช่วง");
    await expect(page.locator("#cueExport")).toBeDisabled();
    await page.locator("#cueNextCheck").click();
    await expect(page.locator("#cueEntry")).toHaveValue("1");
    await expect(page.locator("#cueOriginal")).toContainText("คลาสที่พบน้อย");
    await page.locator("#cueAction").selectOption("modified");
    await page.locator("#cueLabel").selectOption("REST_OR_HOLD");
    await page.locator("#cueAmbiguous").check();
    await page.locator("#cueReason").fill("มือแตะกันเบา ๆ ไม่แน่ใจว่าเป็นการจับ");
    await page.locator("#cueApply").click();
    await page.locator("#cueEntry").selectOption("2");
    await page.locator("#cueAction").selectOption("modified");
    await page.locator("#cueStart").fill("2");
    await page.locator("#cueReason").fill("ช่วงแรกก้มอ่านกระดาษ");
    await page.locator("#cueApply").click();
    const result = await saveDownload(page, () => page.locator("#cueExport").click(), clip + "_A1_auto_reviewed.jsonl");
    const rows = fs.readFileSync(result, "utf8").trim().split("\n").map(line => JSON.parse(line));
    assert.deepEqual(rows.map(row => row.review_action), ["accepted", "modified", "modified", "added"]);
    assert.deepEqual(rows.map(row => row.ambiguous), [false, true, false, false]);
    assert.ok(rows.every(row => row.format === "promptpres-auto-review-v1" && row.tier === "AUTO_REVIEWED" &&
      row.label_source === (row.original_draft ? "model_proposed" : "manual") && row.verified === true));
    const verify = "import json, sys; from research.model.d071 import _review_spans; "
      + "rows = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]; "
      + "drafts = [json.loads(l) for l in open(sys.argv[2], encoding='utf-8')]; "
      + "spans = _review_spans(rows, drafts, sys.argv[3], 8.0, rows[0]['manual_version'], kind='auto'); "
      + "assert [s['ambiguous'] for s in spans['N1_function']] == [False, True], spans; "
      + "assert [(s['start_s'], s['end_s'], s['final_label']) for s in spans['N2_direction']] == "
      + "[(1, 2, 'NOTES'), (2, 8, 'CAMERA_REGION')], spans";
    execFileSync("python", ["-B", "-c", verify, result, draftPath, clip], { cwd: repo, stdio: "inherit" });
    assert.deepEqual(errors, []);
  } finally {
    await context.close();
  }
}

// D-082: the handout folder opens every clip at once, the rater code comes from the folder name,
// and work in progress (results and played time) survives closing the page.
async function checkHandoutPages(browser) {
  // The hand-out copies this page as ตรวจป้ายร่าง.html and ติดป้ายภาพ.html; each opens straight into its own job,
  // and picking the whole rater folder works on both.
  const rater = path.join(root, "handout", "A3");
  const reviewPage = path.join(rater, "1_ตรวจป้ายร่าง_A3", "ตรวจป้ายร่าง.html");
  const visualDir = path.join(rater, "3_ติดป้ายภาพ_A3");
  fs.mkdirSync(path.join(visualDir, "ชุด01", "clips"), { recursive: true });
  fs.copyFileSync(path.join(__dirname, "index.html"), reviewPage);
  fs.copyFileSync(path.join(__dirname, "index.html"), path.join(visualDir, "ติดป้ายภาพ.html"));
  fs.copyFileSync(path.join(kit, "practice", "PRACTICE-01.mp4"), path.join(visualDir, "ชุด01", "clips", "D071-CCCCCCCCCCC1.mp4"));
  fs.writeFileSync(path.join(visualDir, "ชุด01", "A3_order_and_time.csv"), "ลำดับ,คลิป\n1,D071-CCCCCCCCCCC1\n");
  const elsewhere = path.join(root, "Downloads");
  fs.mkdirSync(elsewhere, { recursive: true });
  fs.writeFileSync(path.join(elsewhere, "note.txt"), "not work");
  const context = await browser.newContext({ offline: true });
  const errors = [];
  try {
    const page = await context.newPage();
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(pathToFileURL(reviewPage).href);
    await expect(page.locator("h1")).toHaveText("ตรวจป้ายร่าง");
    await expect(page.locator("#cueReview")).toBeVisible();
    await expect(page.locator("#setup")).toBeHidden();
    await expect(page.locator("#openCueReview")).toBeHidden();
    await expect(page.locator("#cueClose")).toBeHidden();
    await expect(page.locator("#cuePickHelp")).toContainText("A3");
    await expect(page.locator("#cuePickHelp")).toContainText("อัปโหลด");
    await page.locator("#cueFolder").setInputFiles(elsewhere);
    await expect(page.locator("#cueStatus")).toContainText("'Downloads'");
    await page.locator("#cueFolder").setInputFiles(rater);
    await expect(page.locator("#cueWork")).toBeVisible();
    await expect(page.locator("#cueClip option")).toHaveCount(3);
    await expect(page.locator("#cueReviewer")).toHaveValue("A3");
    await expect(page.locator("#cuePickHelp")).toBeHidden();

    await page.goto(pathToFileURL(path.join(visualDir, "ติดป้ายภาพ.html")).href);
    await expect(page.locator("#openCueReview")).toBeHidden();
    await expect(page.locator("#setup .pickHelp")).toContainText("3_ติดป้ายภาพ_A3");
    await page.locator("#folder").setInputFiles(elsewhere);
    await expect(page.locator("#notice")).toContainText("'Downloads'");
    await page.locator("#folder").setInputFiles(rater);
    await expect(page.locator("#clipName")).toContainText("D071-CCCCCCCCCCC1");
    await expect(page.locator("#setNav")).toBeHidden();
    assert.deepEqual(errors, []);
  } finally {
    await context.close();
  }
}

async function checkFolderReview(browser) {
  const folder = path.join(root, "handout", "A3", "1_ตรวจป้ายร่าง_A3");
  fs.mkdirSync(folder, { recursive: true });
  const sample = path.join(kit, "practice", "PRACTICE-01.mp4");
  const t0 = "N13_T0_01", cue = "N13_T1_01", orphan = "N13_T2_01";
  for (const id of [t0, cue, orphan]) fs.copyFileSync(sample, path.join(folder, id + ".mp4"));
  const base = { format: "promptpres-auto-draft-v1", clip_id: t0, scope: "span", flags: [], tier: "DRAFT_AUTO",
    label_source: "model_proposed", verified: false, proposer_version: "test", proposer_sha256: "0".repeat(64) };
  const drafts = [
    { ...base, annotation_id: t0 + "-a1001", layer: "N1_function", start_s: 0, end_s: 4, draft_label: "GESTURE",
      confidence: 0.95, check: false, check_reason: null },
    { ...base, annotation_id: t0 + "-a1002", layer: "N1_function", start_s: 4, end_s: 8,
      draft_label: "REST_OR_HOLD", confidence: 0.6, check: true, check_reason: "low_confidence" },
    { ...base, annotation_id: t0 + "-a2001", layer: "N2_direction", start_s: 0, end_s: 8, draft_label: "CAMERA_REGION",
      confidence: 0.9, check: false, check_reason: null },
  ];
  const draftPath = path.join(folder, t0 + ".jsonl");
  fs.writeFileSync(draftPath, drafts.map(row => JSON.stringify(row)).join("\n") + "\n");
  fs.writeFileSync(path.join(folder, cue + ".jsonl"), JSON.stringify({
    format: "promptpres-cue-draft-v1", annotation_id: cue + "-n1001", clip_id: cue, layer: "N1_function",
    start_s: 1, end_s: 3, draft_label: "GESTURE", scope: "span", tier: "DRAFT_CUE", label_source: "cue_derived",
    verified: false, flags: [] }) + "\n");
  const context = await browser.newContext({ offline: true, acceptDownloads: true });
  const errors = [];
  try {
    const page = await context.newPage();
    page.on("pageerror", error => errors.push(error.message));
    const openFolder = async () => {
      await page.goto(pageUrl);
      await page.locator("#openCueReview").click();
      await page.locator("#cueFolder").setInputFiles(folder);
      await expect(page.locator("#cueWork")).toBeVisible();
    };
    await openFolder();
    await expect(page.locator("#cueReviewer")).toHaveValue("A3");
    await expect(page.locator("#cueReviewer")).toBeDisabled();
    await expect(page.locator("#cueClip option")).toHaveCount(3);
    await expect(page.locator("#cueClip option").nth(2)).toContainText("เปิดไม่ได้");
    await expect(page.locator("#cueStatus")).toContainText("คลิป " + t0);
    await page.locator("#cueVideo").evaluate(player => {
      player.muted = true;
      player.playbackRate = 4;
      return player.play();
    });
    await page.waitForFunction(() => document.querySelector("#cueVideo").ended, null, { timeout: 15000 });
    await page.locator("#cueAcceptWatched").click();
    await expect(page.locator("#cueStatus")).toContainText("มีผลตรวจ 2/3 ช่วง");
    await expect(page.locator("#cueClip option").first()).toContainText("ค้าง 2/3");
    // Close the page and come back: results and the played time return, so the flagged span can be decided now.
    await openFolder();
    await expect(page.locator("#cueStatus")).toContainText("กู้งานที่ทำค้างไว้แล้ว (มีผลตรวจ 2 ช่วง)");
    await expect(page.locator("#cueReviewer")).toHaveValue("A3");
    await page.locator("#cueNextCheck").click();
    await expect(page.locator("#cueEntry")).toHaveValue("1");
    await page.locator("#cueApply").click();
    await expect(page.locator("#cueStatus")).toContainText("มีผลตรวจ 3/3 ช่วง");
    const result = await saveDownload(page, () => page.locator("#cueExport").click(), t0 + "_A3_auto_reviewed.jsonl");
    await expect(page.locator("#cueClip option").first()).toContainText("ดาวน์โหลดแล้ว");
    const verify = "import json, sys; from research.model.d071 import _review_spans; "
      + "rows = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]; "
      + "drafts = [json.loads(l) for l in open(sys.argv[2], encoding='utf-8')]; "
      + "assert [r['reviewer_id'] for r in rows] == ['A3'] * 3, rows; "
      + "assert [r['review_action'] for r in rows] == ['accepted'] * 3, rows; "
      + "spans = _review_spans(rows, drafts, sys.argv[3], 8.0, rows[0]['manual_version'], kind='auto'); "
      + "assert [s['final_label'] for s in spans['N1_function']] == ['GESTURE', 'REST_OR_HOLD'], spans";
    execFileSync("python", ["-B", "-c", verify, result, draftPath, t0], { cwd: repo, stdio: "inherit" });
    // The next unfinished clip is the cue review; the clip without drafts is skipped.
    await page.locator("#cueNextClip").click();
    await expect(page.locator("#cueStatus")).toContainText("คลิป " + cue);
    await expect(page.locator("#cueClip")).toHaveValue("1");
    assert.deepEqual(errors, []);
  } finally {
    await context.close();
  }
}

const PYTHON_VERIFIER = `
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from research.keylog_to_records import keylog_to_records
from research.validate_labels import validate

archive, practice, baseline, *clips = sys.argv[1:]
expected = [f"A2_{clip}.json" for clip in clips]
output = Path(archive).parent / "unzipped"
output.mkdir()
manifest = {clip: {"masked_media_duration_s": 8, "source_offset_s": 0, "source_end_s": 8} for clip in clips}
with ZipFile(archive) as zip_file:
    assert zip_file.testzip() is None
    assert zip_file.namelist() == expected, zip_file.namelist()
    zip_file.extractall(output)
records = [record for name in expected for record in keylog_to_records(output / name, manifest)]
assert not validate(records, manifest)
sample = json.loads((output / expected[0]).read_text(encoding="utf-8"))
assert sample["layers"]["N1_function"] == [
    {"t": 0, "label": "REST_OR_HOLD", "ambiguous": False},
    {"t": 1.8, "label": "GESTURE", "ambiguous": True},
], sample
assert sample["layers"]["N2_direction"] == [
    {"t": 0, "label": "CAMERA_REGION", "ambiguous": False},
    {"t": 4, "label": "NOTES", "ambiguous": False},
], sample
assert sample["holding_notes"] == [[3, 5]], sample
practice_records = keylog_to_records(practice)
assert not validate(practice_records)
assert any(problem.rule == "unknown_blind_id" for problem in validate(practice_records, manifest))

if baseline:
    def comparable(rows):
        return [{key: value for key, value in row.items() if key != "created_at"} for row in rows]
    before = keylog_to_records(baseline, manifest)
    after = keylog_to_records(output / expected[0], manifest)
    assert comparable(before) == comparable(after), (before, after)
`;

async function sampleHand(page, seekTo) {
  await page.keyboard.press("2");
  await seekTo(page, 2.14);
  await page.locator("#video").evaluate(video => Object.defineProperty(video, "paused", {
    configurable: true, value: false,
  }));
  await page.keyboard.press("1");
  await page.locator("#video").evaluate(video => { delete video.paused; });
  await seekTo(page, 3);
  await page.keyboard.press("a");
  await page.keyboard.press("h");
  await seekTo(page, 5);
  await page.keyboard.press("h");
}

async function legacyReplay(browser, ref) {
  const legacyDir = path.join(root, "legacy");
  fs.mkdirSync(legacyDir);
  const source = path.join(legacyDir, "index.html");
  fs.writeFileSync(source, execFileSync("git", ["show", ref + ":research/labeler/index.html"], { cwd: repo }));
  const page = await browser.newPage({ offline: true, acceptDownloads: true });
  await page.goto(pathToFileURL(source).href);
  await page.locator("#annotator").selectOption("A2");
  await page.locator("#file").setInputFiles(path.join(kit, "clips", clips[0] + ".mp4"));
  await page.waitForFunction(() => Number.isFinite(document.querySelector("video").duration));
  await page.locator("#file").evaluate(input => input.blur());
  const legacySeek = async (screen, seconds) => {
    await screen.locator("#video").evaluate((video, t) => { video.currentTime = t; }, seconds);
    await screen.waitForFunction(() => !document.querySelector("video").seeking);
  };
  await sampleHand(page, legacySeek);
  await page.keyboard.press("n");
  await legacySeek(page, 0);
  await page.keyboard.press("1");
  await legacySeek(page, 4);
  await page.keyboard.press("2");
  const filename = await saveDownload(page, () => page.locator("#export").click(), "A2_" + clips[0] + ".json");
  await page.context().close();
  return filename;
}

async function run() {
  makeKit();
  const browser = await chromium.launch({ channel: process.env.PROMPTPRES_TEST_BROWSER_CHANNEL || "chrome" });
  try {
    const context = await browser.newContext({ offline: true, acceptDownloads: true, viewport: { width: 1366, height: 768 } });
    const webRequests = [], errors = [];
    context.on("request", request => {
      if (/^https?:/.test(request.url())) webRequests.push(request.url());
    });
    context.on("page", page => page.on("pageerror", error => errors.push(error.message)));
    let page = await context.newPage();
    const orderPath = path.join(kit, "A2_order_and_time.csv");
    const order = fs.readFileSync(orderPath, "utf8");
    await page.goto(pageUrl);
    fs.writeFileSync(orderPath, "ลำดับ,คลิป\n1,ZZ99-99\n");
    await page.locator("#folder").setInputFiles(kit);
    await expect(page.locator("#notice")).toContainText("ZZ99-99.mp4");
    fs.writeFileSync(orderPath, "ลำดับ,คลิป\n1,ZZ00-03\n2,ZZ00-03\n");
    await page.locator("#folder").setInputFiles(kit);
    await expect(page.locator("#notice")).toContainText("ซ้ำ");
    fs.writeFileSync(orderPath, "ลำดับ,คลิป\n1,ZZ00-03\n");
    await page.locator("#folder").setInputFiles(kit);
    await expect(page.locator("#notice")).toContainText("15 รายการ");
    fs.writeFileSync(orderPath, order);

    await openKit(page, 0);
    await expect(page.locator("#progress")).toContainText("0 จาก 15");
    await expect(page.locator("#exportKit")).toBeDisabled();
    await expect(page.locator("#clipPicker option").nth(1)).toBeDisabled();
    await page.locator("#practice").click();
    await expect(page.locator("#clipName")).toHaveText("คลิปฝึก");
    await expect(page.locator("#play")).toBeEnabled();
    await page.locator(".label-button").nth(1).click();
    await page.keyboard.press("Space");
    await expect(page.locator("#play")).toHaveText("หยุด");
    await page.keyboard.press("Space");
    await seek(page, 0);
    await page.keyboard.press("h");
    await expect(page.locator("#advance")).toBeDisabled();
    await page.keyboard.press("h");
    await finishClip(page);
    await page.locator("#options summary").click();
    const practice = await saveDownload(page, () => page.locator("#export").click(), "A2_PR00-01.json");
    await page.locator("#backToKit").click();
    await clipReady(page, 0);

    await sampleHand(page, seek);
    await page.locator("#advance").click();
    await expect(page.locator("#time")).toHaveText("0:00.0 / 0:08.0");
    await page.locator(".label-button").first().click();
    await seek(page, 4);
    await page.keyboard.press("2");
    await page.close();
    page = await context.newPage();
    await openKit(page, 0);
    await expect(page.locator("#round")).toContainText("การมอง");
    await expect(page.locator("#time")).toHaveText("0:04.0 / 0:08.0");
    await expect(page.locator("#current")).toContainText("มองโน้ต");
    await page.locator("#advance").click();
    await clipReady(page, 1);

    await page.locator("#clipPicker").selectOption(clips[0]);
    await clipReady(page, 0);
    await page.locator("#layerN1").click();
    await expect(page.locator("#layerN2")).toContainText("✓");
    await page.locator("#edit summary").click();
    await page.getByRole("button", { name: /ลบช่วงถือโน้ต/ }).click();
    await expect(page.locator("#progress")).toContainText("0 จาก 15");
    await page.locator("#undo").click();
    await expect(page.locator("#progress")).toContainText("1 จาก 15");
    await page.keyboard.press("a");
    await expect(page.locator("#progress")).toContainText("0 จาก 15");
    await page.keyboard.press("Control+z");
    await expect(page.locator("#progress")).toContainText("1 จาก 15");
    await page.keyboard.press("a");
    await page.keyboard.press("a");
    await page.locator("#advance").click();
    for (let i = 1; i < clips.length; i++) {
      await clipReady(page, i);
      await finishClip(page);
    }
    await expect(page.locator("#progress")).toContainText("15 จาก 15");
    const archive = await saveDownload(page, () => page.locator("#exportKit").click(), "A2_pilot_N1N2.zip");
    const baseline = process.env.PROMPTPRES_LABELER_BASELINE
      ? await legacyReplay(browser, process.env.PROMPTPRES_LABELER_BASELINE) : "";
    execFileSync("python", ["-B", "-c", PYTHON_VERIFIER, archive, practice, baseline, ...clips], { cwd: repo, stdio: "inherit" });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.locator("#edit summary").click();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    assert.deepEqual(errors, []);
    assert.deepEqual(webRequests, []);
    await context.close();

    const storageFailure = await browser.newContext({ offline: true, acceptDownloads: true });
    await storageFailure.addInitScript(() => {
      Storage.prototype.setItem = () => { throw new DOMException("Storage disabled", "QuotaExceededError"); };
    });
    const single = await storageFailure.newPage();
    await single.goto(pageUrl);
    await single.locator("#manual summary").click();
    await single.locator("#annotator").selectOption("A1");
    await single.locator("#file").setInputFiles(path.join(kit, "practice", "PRACTICE-01.mp4"));
    await expect(single.locator("#storageNotice")).toBeVisible();
    await expect(single.locator("#play")).toBeEnabled();
    await finishClip(single);
    await saveDownload(single, () => single.locator("#export").click(), "A1_PR00-01.json");
    await storageFailure.close();
    await checkSupplementalBatch(browser);
    await checkHandoutSets(browser);
    await checkCueReview(browser);
    await checkCueBulkAccept(browser);
    await checkAutoReview(browser);
    await checkFolderReview(browser);
    await checkHandoutPages(browser);
    console.log("Offline labeller passed: pilot compatibility, supplemental kit naming, cue review with provenance, auto-label review, and folder review with saved work.");
  } finally {
    await browser.close();
  }
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
}).finally(() => {
  if (path.dirname(fs.realpathSync(root)) === tempRoot && path.basename(root).startsWith("promptpres-labeler-")) {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
