"use strict";

// End-to-end check of the D-071 recorder with Chrome's fake camera and microphone:
// session setup -> camera check + test record -> all 7 takes (with a retake, an aborted take, an early end,
// a marker and a crash + resume) -> per-speaker ZIP -> research/collector_intake.py -> draft labels.
// Run from the repository root: node research/collector/test.cjs  (Playwright from `npm ci --prefix web`,
// Chrome, ffmpeg and the Python research dependencies).

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const { pathToFileURL } = require("node:url");
const { chromium, expect } = require("../../web/node_modules/@playwright/test");

const repo = path.resolve(__dirname, "../..");
const pageUrl = pathToFileURL(path.join(__dirname, "index.html")).href + "?time_scale=0.05";
const tempRoot = fs.realpathSync(os.tmpdir());
const root = fs.mkdtempSync(path.join(tempRoot, "promptpres-collector-"));
const TIMEOUT = { timeout: 30000 };

// In-memory stand-in for the File System Access folder picker; records every file the page writes.
function fakeFolder() {
  window.__written = {};
  const dir = prefix => ({
    name: prefix || "fake-folder",
    getDirectoryHandle: async name => dir((prefix ? prefix + "/" : "") + name),
    getFileHandle: async name => ({
      createWritable: async () => {
        const parts = [];
        return {
          write: async data => { parts.push(data); },
          close: async () => { window.__written[(prefix ? prefix + "/" : "") + name] = new Blob(parts).size; },
        };
      },
    }),
    requestPermission: async () => "granted",
  });
  window.showDirectoryPicker = async () => dir("");
}

async function newSession(page, speaker, { folder = false } = {}) {
  await page.goto(pageUrl);
  await expect(page.locator("#testBanner")).toBeVisible();
  await page.locator("#speaker").fill("Somchai");
  await page.locator("#start").click();
  await expect(page.locator("#notice")).toContainText("รหัสผู้พูด");
  await page.locator("#speaker").fill(speaker);
  await page.locator("input[name=team][value=no]").check();
  await page.locator("#start").click();
  await expect(page.locator("#notice")).toContainText("ใบยินยอม");
  await page.locator("#consent").check();
  await page.locator("#split").selectOption("pilot");
  if (folder) {
    await page.locator("#pickFolder").click();
    await expect(page.locator("#folderName")).toContainText("fake-folder");
  }
  await page.locator("#start").click();
  await expect(page.locator("#check")).toBeVisible(TIMEOUT);
}

async function testRecord(page) {
  await expect(page.locator("#settings")).toContainText("ตัดเสียงสะท้อน");
  await expect(page.locator("#toBoard")).toBeDisabled();
  await page.locator("#testRecord").click();
  await expect(page.locator("#testOkBox")).toBeVisible(TIMEOUT);
  await expect(page.locator("#testPlay")).toBeVisible();
  await page.locator("#testOk").check();
  await page.locator("#toBoard").click();
  await expect(page.locator("#board")).toBeVisible();
}

async function recordNext(page) {
  await page.locator("#slots button.primary").click();
  await expect(page.locator("#rec")).toBeVisible();
  await expect(page.locator("#review")).toBeVisible(TIMEOUT);
}

async function review(page, decision = "accept") {
  await expect(page.locator("#accept")).toBeDisabled();
  for (const point of ["start", "middle", "end"]) await page.locator(`[data-point=${point}]`).click();
  if (decision === "accept") {
    await page.locator("#accept").click();
  } else {
    await expect(page.locator("#retake")).toBeDisabled();
    await page.locator("#reason").selectOption(decision);
    await page.locator("#retake").click();
  }
  await expect(page.locator("#board")).toBeVisible(TIMEOUT);
}

async function boardCount(page, n) {
  await expect(page.locator("#boardTitle")).toContainText("ผ่านแล้ว " + n + "/7");
}

const PYTHON_VERIFIER = `
import csv, json, sys
from pathlib import Path
from zipfile import ZipFile
from research import collector_intake as ci

archive, private = Path(sys.argv[1]), Path(sys.argv[2])
with ZipFile(archive) as z:
    assert z.testzip() is None
    names = sorted(z.namelist())
    session = json.loads(z.read("session.json"))
    steps = ci.read_csv(z.read("steps.csv").decode("utf-8"))
    markers = ci.read_csv(z.read("markers.csv").decode("utf-8"))
clips = ["N01_T0_01", "N01_T1_02", "N01_T2_03", "N01_T3_01", "N01_T1_03", "N01_T2_04", "N01_T3_02"]
assert names == sorted(["markers.csv", "session.json", "steps.csv", *(f"video/{c}.webm" for c in clips)]), names
assert session["clips"] == clips, session["clips"]
status = {t["clip_id"]: (t["status"], t.get("reason")) for t in session["takes"]}
assert status["N01_T1_01"] == ("rejected", "audio"), status
assert status["N01_T2_01"] == ("rejected", "operator_abort"), status
assert status["N01_T2_02"] == ("interrupted", "interrupted"), status
assert session["consent_paper_signed"] is True and session["team_member"] is False and session["split"] == "pilot"
assert session["test_record"]["ok"] is True
audio = session["camera"]["audio"]
assert audio["echoCancellation"] is False and audio["noiseSuppression"] is False and audio["autoGainControl"] is False, audio
assert session["camera"]["video"]["width"] == 1280 and session["camera"]["video"]["height"] == 720, session["camera"]["video"]
plan = {p["slot"]: [(s["code"], s["variant"]) for s in p["steps"] if s["block"] == "main"] for p in session["plan"]}
assert plan["T1-1"] != plan["T1-2"] and sorted(plan["T1-1"]) == sorted(plan["T1-2"]), plan
assert any(s["block"] == "rapid" for s in session["plan"][1]["steps"])
assert [m["clip_id"] for m in markers] == ["N01_T0_01"], markers
t0 = [r for r in steps if r["clip_id"] == "N01_T0_01" and r["kind"] == "cue"]
assert len(t0) == 1 and float(t0[0]["offset_s"]) < 180 * 0.05 - 1, t0
for clip in clips:
    rows = [r for r in steps if r["clip_id"] == clip]
    kinds = [r["kind"] for r in rows]
    assert kinds[0] == "transition" and "cue" in kinds, (clip, kinds)
    assert all(float(a["offset_s"]) <= float(b["onset_s"]) + 1e-6 for a, b in zip(rows, rows[1:])), clip

assert ci.main([str(archive), "--private-root", str(private), "--allow-test"]) == 0
with open(private / "register.csv", encoding="utf-8") as f:
    register = list(csv.DictReader(f))
assert sorted(r["clip_id"] for r in register) == sorted(clips)
assert all(r["fps"] == "30.0" and r["width"] == "1280" and r["height"] == "720" for r in register), register
drafts = [json.loads(line) for line in (private / "drafts" / "N01_cue_draft.jsonl").read_text(encoding="utf-8").splitlines()]
assert {d["layer"] for d in drafts} == {"N1_function", "N2_direction", "S3_voice"}
assert not any(d["clip_id"] == "N01_T0_01" for d in drafts)
assert all(d["verified"] is False and d["label_source"] == "cue_derived" and d["start_s"] < d["end_s"] for d in drafts)
cue_rows = [r for r in steps if r["kind"] == "cue" and r["layer"]]
assert len(drafts) == len(cue_rows), (len(drafts), len(cue_rows))
print(f"intake: {len(register)} clips, {len(drafts)} draft records")
`;

async function run() {
  const browser = await chromium.launch({
    channel: process.env.PROMPTPRES_TEST_BROWSER_CHANNEL || "chrome",
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"],
  });
  try {
    const context = await browser.newContext({ offline: true, acceptDownloads: true, viewport: { width: 1366, height: 768 } });
    const webRequests = [], errors = [];
    context.on("request", request => { if (/^https?:/.test(request.url())) webRequests.push(request.url()); });
    context.on("page", page => {
      page.on("pageerror", error => errors.push(error.message));
      page.on("dialog", dialog => dialog.accept());
    });
    let page = await context.newPage();
    await newSession(page, "N01");
    await testRecord(page);
    await expect(page.locator("#slots tr")).toHaveCount(7);

    // T0: marker, then end early (confirm dialog because it is shorter than the 2-minute minimum).
    await page.locator("#slots button.primary").click();
    await expect(page.locator("#cueBadge")).toHaveText("นำเสนอปกติ", TIMEOUT);
    await page.keyboard.press("m");
    await expect(page.locator("#mark")).toContainText("1 จุด");
    await page.locator("#endTake").click();
    await expect(page.locator("#review")).toBeVisible(TIMEOUT);
    await expect(page.locator("#markerBox input")).toHaveCount(1);
    await page.locator("#markerBox input").fill("ผู้พูดหันหลัง");
    await page.locator("#markerBox input").dispatchEvent("change");
    await review(page);
    await boardCount(page, 1);

    // T1 rep 1: first attempt is sent back for a retake, the second is accepted.
    await recordNext(page);
    await review(page, "audio");
    await boardCount(page, 1);
    await expect(page.locator("#slots")).toContainText("ต้องอัดใหม่ (1 ครั้ง)");
    await recordNext(page);
    await review(page);

    // T2 rep 1: abort during recording, then the browser tab dies mid-take; resume and redo.
    await page.locator("#slots button.primary").click();
    await expect(page.locator("#recStep")).toContainText("ขั้น 2", TIMEOUT);
    await page.locator("#abort").click();
    await expect(page.locator("#board")).toBeVisible(TIMEOUT);
    await boardCount(page, 2);
    await page.locator("#slots button.primary").click();
    await expect(page.locator("#recStep")).toContainText("ขั้น 2", TIMEOUT);
    await page.close();

    page = await context.newPage();
    await page.goto(pageUrl);
    await expect(page.locator("#resumeList")).toContainText("ผ่านแล้ว 2/7");
    await page.getByRole("button", { name: "ทำต่อ N01" }).click();
    await expect(page.locator("#board")).toBeVisible(TIMEOUT);
    await expect(page.locator("#history")).toContainText("interrupted");
    await boardCount(page, 2);
    for (let n = 3; n <= 7; n++) {
      await recordNext(page);
      await review(page);
      await boardCount(page, n);
    }
    const [download] = await Promise.all([page.waitForEvent("download"), page.locator("#export").click()]);
    assert.equal(download.suggestedFilename(), "N01_D071.zip");
    const archive = path.join(root, "N01_D071.zip");
    await download.saveAs(archive);
    execFileSync("python", ["-B", "-c", PYTHON_VERIFIER, archive, path.join(root, "private")], { cwd: repo, stdio: "inherit" });
    assert.deepEqual(errors, []);
    assert.deepEqual(webRequests, []);
    await context.close();

    // Folder autosave: accepted takes and session files are written as soon as they are accepted.
    const folderContext = await browser.newContext({ offline: true, acceptDownloads: true });
    await folderContext.addInitScript(fakeFolder);
    const folderPage = await folderContext.newPage();
    folderPage.on("dialog", dialog => dialog.accept());
    await newSession(folderPage, "N02", { folder: true });
    await testRecord(folderPage);
    await folderPage.locator("#slots button.primary").click();
    await expect(folderPage.locator("#cueBadge")).toHaveText("นำเสนอปกติ", TIMEOUT);
    await folderPage.locator("#endTake").click();
    await expect(folderPage.locator("#review")).toBeVisible(TIMEOUT);
    await review(folderPage);
    await folderPage.locator("#export").click();
    await expect(folderPage.locator("#exportState")).toContainText("ลงโฟลเดอร์", TIMEOUT);
    const written = await folderPage.evaluate(() => window.__written);
    for (const name of ["N02/video/N02_T0_01.webm", "N02/steps.csv", "N02/markers.csv", "N02/session.json", "N02_D071.zip"]) {
      assert.ok(written[name] > 0, name + " was not written: " + JSON.stringify(written));
    }
    await folderPage.locator("#wipe").click();
    await expect(folderPage.locator("#setup")).toBeVisible();
    await expect(folderPage.locator("#resumeBox")).toBeHidden();
    await folderContext.close();
    console.log("Offline recorder passed: setup checks, test record, 7 takes with retake/abort/crash-resume, ZIP, intake and draft labels, folder autosave.");
  } finally {
    await browser.close();
  }
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
}).finally(() => {
  if (path.dirname(fs.realpathSync(root)) === tempRoot && path.basename(root).startsWith("promptpres-collector-")) {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
