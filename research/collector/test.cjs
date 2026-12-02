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
const pageUrl = pathToFileURL(process.env.D071_FIELD_HTML || path.join(__dirname, "index.html")).href + "?time_scale=0.05";
const tempRoot = fs.realpathSync(os.tmpdir());
const root = fs.mkdtempSync(path.join(tempRoot, "promptpres-collector-"));
const TIMEOUT = { timeout: 30000 };
const dual = !process.env.D071_LEGACY;
const scriptedReading = dual && !process.env.D071_NATURAL;
const pilot = dual ? "N91" : "N01";
const archiveTopic = process.env.D071_ARCHIVE_TOPIC || (process.env.D071_FIELD_HTML || !scriptedReading ? "" : "31");
const topicId = archiveTopic || "01";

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
          close: async () => {
            const file = new Blob(parts);
            window.__written[(prefix ? prefix + "/" : "") + name] = file.size;
            if (name.endsWith(".zip")) window.__practiceZip = file;
          },
        };
      },
    }),
    requestPermission: async () => "granted",
  });
  window.showDirectoryPicker = async () => dir("");
}

async function newSession(page, speaker, { folder = false, mode = "pilot", expectDenial = false } = {}) {
  await page.goto(pageUrl);
  await expect(page.locator("#testBanner")).toBeVisible();
  await page.locator("#start").click();
  await expect(page.locator("#notice")).toContainText("เลือกประเภทงาน");
  await page.locator("#split").selectOption(mode);
  await page.locator("#speaker").fill("Somchai");
  await page.locator("#start").click();
  await expect(page.locator("#notice")).toContainText("รหัสผู้พูด");
  await page.locator("#speaker").fill(speaker);
  await page.locator("input[name=team][value=no]").check();
  await page.locator("#start").click();
  await expect(page.locator("#notice")).toContainText("ใบยินยอม");
  await page.locator("#consent").check();
  if (dual) {
    await expect(page.locator("#topic option")).toHaveCount(archiveTopic ? 46 : 31);
    await page.locator("#topic").selectOption(topicId);
    if (archiveTopic) {
      await expect(page.locator("#topicKeywords")).toContainText("คำช่วยจำตอนซ้อม");
      const words = (await page.locator("#topicKeywords").textContent()).split(" → ");
      assert.equal(words.length, 4);
      await page.locator("#topic").selectOption("01");
      await expect(page.locator("#topicKeywords")).toBeHidden();
      await expect(page.locator("#topicHelp")).toContainText("หมาป่า");
      await page.locator("#topic").selectOption(topicId);
    } else {
      await expect(page.locator("#topicHelp")).toContainText("หมาป่า");
    }
  }
  if (folder) {
    await page.locator("#pickFolder").click();
    await expect(page.locator("#folderName")).toContainText("fake-folder");
  }
  await page.locator("#start").click();
  if (expectDenial) await expect(page.locator("#retryCamera")).toBeVisible(TIMEOUT);
  else await expect(page.locator("#check")).toBeVisible(TIMEOUT);
}

async function connectDisplay(page) {
  const [screen] = await Promise.all([page.waitForEvent("popup"), page.locator("#openDisplay").click()]);
  await expect(screen.locator("h1")).toContainText("อ่านบรรทัดนี้");
  // The test browser has one screen, so the page asks the operator to confirm a single-screen setup.
  if (await page.locator("#oneScreenBox").isVisible()) {
    await expect(page.locator("#checkNext")).toContainText("ย้ายจอผู้พูด");
    await page.locator("#oneScreen").check();
  }
  await page.locator("#displayOk").check();
  return screen;
}

async function testRecord(page) {
  await expect(page.locator("#settings")).toContainText("ตัดเสียงสะท้อน");
  await expect(page.locator("#toBoard")).toBeDisabled();
  await page.locator("#testRecord").click();
  await expect(page.locator("#testOkBox")).toBeVisible(TIMEOUT);
  await expect(page.locator("#testPlay")).toBeVisible();
  if (dual) await expect(page.locator("#toBoard")).toBeDisabled();
  await page.locator("#testOk").check();
  await page.locator("#toBoard").click();
  await expect(page.locator("#board")).toBeVisible();
}

async function startNext(page) {
  await page.locator("#slots button.primary").click();
  if (dual && await page.locator("#rehearsalTools").isVisible()) {
    await expect(page.locator("#rehearsalState")).toContainText("ยังไม่ได้อัด");
    while (await page.locator("#nextDemo").isEnabled()) await page.locator("#nextDemo").click();
    await page.locator("#confirmDemo").click();
  }
}

async function recordNext(page) {
  await startNext(page);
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

async function verifyRecovery(browser) {
  const context = await browser.newContext({ offline: true });
  try {
    const page = await context.newPage();
    await page.addInitScript(() => {
      const open = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      let attempts = 0;
      navigator.mediaDevices.getUserMedia = async options => {
        if (!attempts++) throw new DOMException("simulated denial", "NotAllowedError");
        return open(options);
      };
    });
    await newSession(page, "N92", { expectDenial: true });
    await expect(page.getByRole("button", { name: "ทำต่อ N92" })).toBeVisible();
    await page.locator("#retryCamera").click();
    await expect(page.locator("#check")).toBeVisible();
    await expect(page.locator("#toBoard")).toBeDisabled();
    const title = await page.evaluate(() => cueTitle(TAKES.T3.steps.find(step => step.variant === "er")));
    assert.ok(title.includes("เอ่อ"), title);
    await page.evaluate(() => {
      show("review");
      openReview({ clip_id: "N92_T0_01", duration_s: 40, review: {}, markers: [] },
        new Blob(["broken file"], { type: "video/webm" }));
    });
    await expect(page.locator("#reviewState")).toContainText("เปิดวิดีโอไม่ได้");
    await expect(page.locator("#accept")).toBeDisabled();
    for (const point of ["start", "middle", "end"]) await expect(page.locator(`[data-point=${point}]`)).toBeDisabled();
    await page.locator("#reason").selectOption("audio");
    await expect(page.locator("#retake")).toBeEnabled();
  } finally {
    await context.close();
  }
}

async function verifyHandoff(context, page, archive, display) {
  const output = process.env.D071_DEMO_ROOT || path.join(root, "field");
  const build = input => execFileSync("python", ["-X", "utf8", "-m", "research.field_handoff", input,
    "--private-root", output, "--demo"], { cwd: repo, timeout: 240000, encoding: "utf8" }).trim();
  const first = path.dirname(build(archive));
  assert.equal(path.dirname(build(archive)), first);
  const read = (packet, name) => JSON.parse(fs.readFileSync(path.join(packet, name), "utf8"));
  const status = read(first, "status.json");
  assert.equal(status.status, "demo");
  assert.equal(status.clips.length, 7);
  assert.equal(read(first, "qc.json").length, 7);
  assert.ok(fs.existsSync(path.join(first, "original.zip")));
  const python = (script, ...args) => JSON.parse(execFileSync("python", ["-B", "-X", "utf8", "-c", script, ...args],
    { cwd: repo, encoding: "utf8", timeout: 60000 }));
  const kit = python(`
from pathlib import Path
import json, sys
from research import field_workflow as w
p = Path(sys.argv[1])
clips = w.clip_states(p)
assert any(c["qc_status"] == "review" for c in clips)
assert all(not any(j["source"] == c["clip_id"] for j in w.eligible_jobs(p))
           for c in clips if c["qc_status"] == "review")
for clip in clips:
    if clip["qc_status"] == "review":
        w.decide(p, clip["clip_id"], "use", "simulated check only", "ffmpeg")
with w.lock(p):
    kit = w.refresh(p, "ffmpeg")
print(json.dumps(str(kit)))
`, first);
  const a1 = path.join(kit, "kits", "A1");
  const visual = await context.newPage();
  await visual.goto(pathToFileURL(path.join(a1, "label_video.html")).href);
  await visual.locator("#folder").setInputFiles(a1);
  while (true) {
    await expect(visual.locator("#play")).toBeEnabled(TIMEOUT);
    await visual.locator(".label-button").first().click();
    await visual.locator("#advance").click();
    await visual.locator(".label-button").first().click();
    await visual.locator("#advance").click();
    if (await visual.locator("#exportKit").isEnabled()) break;
  }
  const [videoZip] = await Promise.all([visual.waitForEvent("download"), visual.locator("#exportKit").click()]);
  assert.match(videoZip.suggestedFilename(), /^A1_D071-[A-F0-9]{12}_N1N2\.zip$/);
  const visualReturn = path.join(root, videoZip.suggestedFilename());
  await videoZip.saveAs(visualReturn);
  await visual.close();
  const audioKit = ["A1", "A2", "A3"].map(id => path.join(kit, "kits", id))
    .find(dir => fs.existsSync(path.join(dir, "audio")));
  const audioId = path.basename(audioKit);
  const audioFile = fs.readdirSync(path.join(audioKit, "audio"))[0];
  const audio = await context.newPage();
  await audio.goto(pathToFileURL(path.join(audioKit, "label_audio.html")).href);
  await audio.locator("#media").setInputFiles(path.join(audioKit, "audio", audioFile));
  await expect(audio.locator("#clip")).toHaveValue(audioFile.slice(0, -4));
  await audio.locator("#reviewer").selectOption(audioId);
  await audio.locator("#complete").check();
  const [audioCsv] = await Promise.all([audio.waitForEvent("download"), audio.locator("#export").click()]);
  assert.equal(audioCsv.suggestedFilename(), audioFile.slice(0, -4) + "_" + audioId + "_gt_events.csv");
  const audioReturn = path.join(root, audioCsv.suggestedFilename());
  await audioCsv.saveAs(audioReturn);
  await audio.close();
  const job = read(first, "workflow/jobs.json").find(j => j.kind === "cue" && j.slot.join("-") === "T1-1");
  const cueKit = path.join(kit, "cue_review", job.reviewer);
  const cues = await context.newPage();
  await cues.goto(pathToFileURL(path.join(cueKit, "review_cues.html")).href);
  await cues.locator("#openCueReview").click();
  await cues.locator("#cueMedia").setInputFiles(path.join(cueKit, job.source + ".mp4"));
  const draft = path.join(cueKit, job.source + ".jsonl");
  await cues.locator("#cueDrafts").setInputFiles(draft);
  await cues.locator("#cueLoad").click();
  await expect(cues.locator("#cueWork")).toBeVisible();
  await cues.locator("#cueReviewer").selectOption(job.reviewer);
  const count = fs.readFileSync(draft, "utf8").trim().split("\n").length;
  for (let i = 0; i < count; i++) {
    await cues.locator("#cueEntry").selectOption(String(i));
    await cues.locator("#cueAction").selectOption("rejected");
    await cues.locator("#cueReason").fill("simulated clip");
    await cues.locator("#cueApply").click();
  }
  const [cueJson] = await Promise.all([cues.waitForEvent("download"), cues.locator("#cueExport").click()]);
  const cueReturn = path.join(root, cueJson.suggestedFilename());
  await cueJson.saveAs(cueReturn);
  await cues.close();
  const receive = (packet, ...files) => python(`
import json, sys
from pathlib import Path
from research.field_returns import receive
print(json.dumps(receive(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]])))
`, packet, ...files);
  const firstReturn = receive(first, visualReturn, audioReturn, cueReturn);
  assert.ok(firstReturn.length >= 3 && firstReturn.every(r => r.status === "accepted"), JSON.stringify(firstReturn));
  assert.ok(receive(first, visualReturn, audioReturn, cueReturn).every(r => r.status === "duplicate"));
  const wrongReviewer = path.join(root, path.basename(audioReturn).replace(audioId, "A9"));
  fs.copyFileSync(audioReturn, wrongReviewer);
  assert.equal(receive(first, wrongReviewer)[0].status, "rejected");
  if (process.env.D071_CUE_SCREENSHOT) {
    await page.locator('#slots button[data-slot="T1-1"]').click();
    await expect(display.locator("main")).toHaveAttribute("data-mode", "cue", TIMEOUT);
    await display.screenshot({ path: process.env.D071_CUE_SCREENSHOT });
  } else {
    await page.locator('#slots button[data-slot="T1-1"]').click();
  }
  await expect(page.locator("#review")).toBeVisible(TIMEOUT);
  await review(page);
  await boardCount(page, 7);
  const [replacement] = await Promise.all([page.waitForEvent("download"), page.locator("#export").click()]);
  assert.equal(replacement.suggestedFilename(), pilot + "_D071_r02.zip");
  const revisedArchive = path.join(root, replacement.suggestedFilename());
  await replacement.saveAs(revisedArchive);
  const revised = path.dirname(build(revisedArchive));
  assert.notEqual(revised, first);
  assert.equal(path.dirname(build(archive)), first);
  const latest = read(path.dirname(first), "current.json");
  assert.equal(path.basename(revised), latest.sha256);
  assert.equal(latest.previous_sha256, status.sha256);
  assert.equal(latest.clips.filter(clip => clip.take === "T1" && clip.rep === 1)[0].clip_id, pilot + "_T1_04");
  assert.equal(receive(revised, cueReturn)[0].status, "rejected");
  const stableReturns = receive(revised, visualReturn, audioReturn).filter(r => r.status === "duplicate");
  assert.ok(stableReturns.length >= 2);
  const unchanged = read(revised, "workflow/jobs.json").filter(j => j.source !== pilot + "_T1_04");
  for (const job of unchanged) {
    const old = read(first, "workflow/jobs.json").find(j => j.file === job.file);
    assert.equal(old?.reviewer, job.reviewer);
  }
  console.log("Handoff passed: quality report, blind video and S3 returns, repeat import, replacement and prior ZIP history.");
  console.log("Verified simulated report: " + path.join(revised, "ตรวจคุณภาพ.html"));
}

const PYTHON_VERIFIER = `
import csv, json, sys
from pathlib import Path
from zipfile import ZipFile
import pytest
from research import collector_intake as ci

archive, private = Path(sys.argv[1]), Path(sys.argv[2])
pilot = sys.argv[3]
topic_id = sys.argv[4]
dual = pilot == 'N91'
with ZipFile(archive) as z:
    assert z.testzip() is None
    names = sorted(z.namelist())
    session = json.loads(z.read("session.json"))
    steps = ci.read_csv(z.read("steps.csv").decode("utf-8"))
    markers = ci.read_csv(z.read("markers.csv").decode("utf-8"))
clips = ["N01_T0_01", "N01_T1_02", "N01_T2_03", "N01_T3_01", "N01_T1_03", "N01_T2_04", "N01_T3_02"]
clips = [c.replace("N01", pilot) for c in clips]
assert names == sorted(["markers.csv", "session.json", "steps.csv", *(f"video/{c}.webm" for c in clips)]), names
assert session["clips"] == clips, session["clips"]
status = {t["clip_id"]: (t["status"], t.get("reason")) for t in session["takes"]}
assert status[pilot + "_T1_01"] == ("rejected", "audio"), status
assert status[pilot + "_T2_01"] == ("rejected", "display_lost" if dual else "operator_abort"), status
assert status[pilot + "_T2_02"] == ("interrupted", "interrupted"), status
assert session["consent_paper_signed"] is True and session["team_member"] is False and session["split"] == "pilot"
assert session["test_record"]["ok"] is True
audio = session["camera"]["audio"]
assert audio["echoCancellation"] is False and audio["noiseSuppression"] is False and audio["autoGainControl"] is False, audio
assert session["camera"]["video"]["width"] == 1280 and session["camera"]["video"]["height"] == 720, session["camera"]["video"]
plan = {p["slot"]: [(s["code"], s["variant"]) for s in p["steps"] if s["block"] == "main"] for p in session["plan"]}
assert plan["T1-1"] != plan["T1-2"] and sorted(plan["T1-1"]) == sorted(plan["T1-2"]), plan
assert any(s["block"] == "rapid" for s in session["plan"][1]["steps"])
assert [m["clip_id"] for m in markers if m["clip_id"].endswith("_T0_01")] == [pilot + "_T0_01"], markers
t0 = [r for r in steps if r["clip_id"] == pilot + "_T0_01" and r["kind"] == "cue"]
if dual:
    assert session["topic_id"] == topic_id and session["display_mode"] == "extended"
    assert session["rehearsed"] == ["T1", "T2", "T3"]
    assert all(float(r["onset_s"]) >= float(r["requested_onset_s"]) >= 0 for r in steps)
    assert not t0[0]["signal_s"]
if session["scenario_version"] == ci.READING_SCENARIO:
    from research.field_handoff import slot_map
    data = ci.read_archive(archive, True)
    assert len(slot_map(data)) == 7
    assert t0[0]["code"] == "READ_BASELINE" and t0[0]["reading_id"] == f"{topic_id}-T0-1-1-read"
    assert all(r["reading_th"] and r["reading_id"] for r in steps if r["kind"] == "cue")
    if topic_id in {"31", "45"}:
        assert session["tool_version"] == "promptpres-collector-v1.7"
        assert session["topic_bank"] == "D071-topics-45-v1"
        data["session"]["topic_bank"] = "D071-school-topics-30-v1"
        with pytest.raises(ValueError, match="บัตรหัวข้อ"):
            slot_map(data)
        data["session"]["topic_bank"] = session["topic_bank"]
        data["session"]["topic_id"] = "46"
        with pytest.raises(ValueError, match="บัตรหัวข้อ"):
            slot_map(data)
        data["session"]["topic_id"] = topic_id
        cue = next(row for row in data["steps"][clips[0]] if row["kind"] == "cue")
        cue["reading_th"] = "ข้อความไม่ตรงกับแผน"
        with pytest.raises(ValueError, match="ข้อความหรือรหัสบทอ่าน"):
            slot_map(data)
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
if session["scenario_version"] == ci.READING_SCENARIO:
    assert {r["speech_mode"] for r in register if r["take"] == "T0"} == {"read_baseline"}
    assert {r["speech_mode"] for r in register if r["take"] != "T0"} == {"read_cued"}
    assert {r["topic_id"] for r in register} == {topic_id}
    assert {r["reading_version"] for r in register} == {session["reading_version"]}
assert all(r["fps"] == "30.0" and r["width"] == "1280" and r["height"] == "720" for r in register), register
drafts = [json.loads(line) for line in (private / "drafts" / (pilot + "_cue_draft.jsonl")).read_text(encoding="utf-8").splitlines()]
assert {d["layer"] for d in drafts} == {"N1_function", "N2_direction", "S3_voice"}
assert not any(d["clip_id"] == pilot + "_T0_01" for d in drafts)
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
    if (dual) await verifyRecovery(browser);
    const context = await browser.newContext({ offline: true, acceptDownloads: true, viewport: { width: 1366, height: 768 } });
    const webRequests = [], errors = [];
    context.on("request", request => { if (/^https?:/.test(request.url())) webRequests.push(request.url()); });
    context.on("page", page => {
      page.on("pageerror", error => errors.push(error.message));
      page.on("dialog", dialog => dialog.accept());
    });
    let page = await context.newPage();
    await newSession(page, pilot);
    let screen = dual ? await connectDisplay(page) : null;
    await testRecord(page);
    await expect(page.locator("#slots tr")).toHaveCount(7);
    if (scriptedReading) {
      await expect(page.locator("#readingOutline details")).toHaveCount(7);
      const [notes] = await Promise.all([page.waitForEvent("popup"), page.locator("#printReading").click()]);
      await expect(notes.locator("section")).toHaveCount(2);
      await expect(notes.locator(".card")).toHaveCount(8);
      const expected = await page.evaluate(() => sess.plan.filter(slot => slot.take === "T2")
        .flatMap(slot => slot.steps.filter(step => step.block === "main").map(step => step.reading_th)));
      assert.deepEqual(await notes.locator(".card p").allTextContents(), expected);
      if (archiveTopic) await expect(notes.locator("h2").first()).toContainText(
        await page.evaluate(id => topicFor(id)[1], topicId));
      await notes.close();
    }

    // T0: marker, then end early (confirm dialog because it is shorter than the 2-minute minimum).
    await page.locator("#slots button.primary").click();
    await expect(page.locator("#cueBadge")).toHaveText(scriptedReading ? "อ่านปกติ" : "นำเสนอปกติ", TIMEOUT);
    if (dual) {
      const title = await page.evaluate(id => topicFor(id)[1], topicId);
      await expect(screen.locator("h1")).toHaveText(title);
      await expect(screen.locator("canvas")).toBeHidden();
      if (scriptedReading) {
        const reading = await page.evaluate(id => READINGS[id].paragraphs[0], topicId);
        await expect(screen.locator("#reading")).toContainText(reading);
        await expect(screen.locator("#reading")).not.toContainText("คำช่วยจำตอนซ้อม");
        await page.locator("#scrollReadingDown").click();
        assert.ok(await screen.locator("article").evaluate(node => node.scrollTop > 0));
        await page.locator("#scrollReadingUp").click();
        assert.equal(await screen.locator("article").evaluate(node => node.scrollTop), 0);
        // Keys on the operator screen (focus stays there; a clicker sends PageUp/PageDown) scroll the script.
        await page.keyboard.press("PageDown");
        assert.ok(await screen.locator("article").evaluate(node => node.scrollTop > 0));
        await expect(page.locator("#cueNext")).toContainText("%");
        await expect(screen.locator("#next")).toContainText("อ่านไปแล้ว");
        await page.keyboard.press("PageUp");
        assert.equal(await screen.locator("article").evaluate(node => node.scrollTop), 0);
        // F5 / Ctrl+R on the presenter screen are blocked (a reloaded page cannot be reached from file://).
        for (const init of [{ key: "F5" }, { key: "r", ctrlKey: true }]) {
          assert.ok(await screen.evaluate(init => !document.dispatchEvent(new KeyboardEvent("keydown", { ...init, cancelable: true })), init));
        }
      }
    }
    await page.keyboard.press("m");
    await expect(page.locator("#mark")).toContainText("1 จุด");
    await page.locator("#endTake").click();
    await expect(page.locator("#review")).toBeVisible(TIMEOUT);
    await expect(page.locator("#markerBox input")).toHaveCount(1);
    await page.locator("#markerBox input").first().fill("ผู้พูดหันหลัง");
    await page.locator("#markerBox input").first().dispatchEvent("change");
    await review(page);
    await boardCount(page, 1);

    if (dual && scriptedReading) {
      // The presenter screen carries the full instruction and script, like the operator centre.
      const views = await page.evaluate(() => {
        const slot = take => sess.plan.find(p => p.take === take && p.rep === 1);
        const all = take => slot(take).steps.map((s, i) => ({ s, cue: stepView(slot(take), i, true), prep: stepView(slot(take), i, false) }));
        return { t1: all("T1"), t2: all("T2"), t3: all("T3") };
      });
      for (const { s, cue, prep } of [...views.t1, ...views.t3]) {
        assert.equal(cue.detail, s.th);
        assert.equal(cue.reading, s.reading_th);
        assert.equal(prep.reading, s.reading_th);
        assert.ok(cue.next.startsWith("ต่อไป") || cue.next === "ขั้นสุดท้ายของเทกนี้", cue.next);
      }
      for (const [i, { s, cue, prep }] of views.t2.entries()) {
        assert.equal(cue.detail, s.th);
        assert.equal(prep.reading, s.reading_th);
        if (s.variant === "camera") assert.equal(cue.reading, s.reading_th);
        else assert.equal(cue.reading, "");
        if (s.variant === "head_down" || s.variant === "eyes_down") {
          assert.ok(cue.where.includes(s.block === "rapid" ? "ใบโน้ต (ขั้น 5–10)" : "ใบโน้ต ขั้น " + (i + 1)), cue.where);
        }
        if (s.variant === "side") assert.ok(cue.where.includes("ประโยคที่จำไว้"), cue.where);
      }
      // 3-2-1 shows on the presenter screen too.
      await page.evaluate(() => displayCount(2));
      await expect(screen.locator("#count")).toHaveText("2");
      await page.evaluate(() => displayCount(0));
      await expect(screen.locator("#count")).toBeHidden();
    }

    // T1 rep 1: first attempt is sent back for a retake, the second is accepted.
    await recordNext(page);
    await review(page, "audio");
    await boardCount(page, 1);
    await expect(page.locator("#slots")).toContainText("ต้องอัดใหม่ (1 ครั้ง)");
    await recordNext(page);
    await review(page);

    // T2 rep 1: abort during recording, then the browser tab dies mid-take; resume and redo.
    await startNext(page);
    await expect(page.locator("#recStep")).toContainText("ขั้น 2", TIMEOUT);
    if (dual) await screen.close();
    else await page.locator("#abort").click();
    await expect(page.locator("#board")).toBeVisible(TIMEOUT);
    await boardCount(page, 2);
    if (dual) {
      await expect(page.locator("#boardNotice")).toContainText("จอผู้พูดหลุด");
      await startNext(page);
      await expect(page.locator("#check")).toBeVisible();
      await expect(page.locator("#toBoard")).toBeDisabled();
      screen = await connectDisplay(page);
      await page.locator("#toBoard").click();
    }
    await startNext(page);
    await expect(page.locator("#recStep")).toContainText("ขั้น 2", TIMEOUT);
    await page.close();

    page = await context.newPage();
    await page.goto(pageUrl);
    await expect(page.locator("#resumeList")).toContainText("ผ่านแล้ว 2/7");
    await page.getByRole("button", { name: "ทำต่อ " + pilot }).click();
    if (dual) {
      await expect(page.locator("#check")).toBeVisible();
      if (screen && !screen.isClosed()) await screen.close();
      screen = await connectDisplay(page);
      await page.locator("#toBoard").click();
    }
    await expect(page.locator("#board")).toBeVisible(TIMEOUT);
    await expect(page.locator("#history")).toContainText("interrupted");
    await boardCount(page, 2);
    let first = 3;
    if (dual) {
      // A presenter screen covered for under 2 s does not stop the take; it leaves a marker instead.
      await startNext(page);
      await expect(page.locator("#recStep")).toContainText("ขั้น 2", TIMEOUT);
      await screen.evaluate(() => Object.defineProperty(document, "hidden", { configurable: true, get: () => true }));
      await expect(page.locator("#recWarn")).toBeVisible();
      await page.waitForTimeout(700);
      await screen.evaluate(() => delete document.hidden);
      await expect(page.locator("#recWarn")).toBeHidden();
      await expect(page.locator("#review")).toBeVisible(TIMEOUT);
      assert.ok((await page.evaluate(() => reviewing.markers.map(m => m.note))).some(note => note.includes("ถูกบัง")));
      await review(page);
      await boardCount(page, 3);
      first = 4;
    }
    for (let n = first; n <= 7; n++) {
      await recordNext(page);
      await review(page);
      await boardCount(page, n);
    }
    const [download] = await Promise.all([page.waitForEvent("download"), page.locator("#export").click()]);
    assert.equal(download.suggestedFilename(), pilot + "_D071.zip");
    const archive = path.join(root, pilot + "_D071.zip");
    await download.saveAs(archive);
    execFileSync("python", ["-B", "-X", "utf8", "-c", PYTHON_VERIFIER, archive, path.join(root, "private"), pilot, topicId], { cwd: repo, stdio: "inherit" });
    if (process.env.D071_TEST_ARCHIVE) fs.copyFileSync(archive, process.env.D071_TEST_ARCHIVE);
    if (dual && process.env.D071_HANDOFF_TEST) await verifyHandoff(context, page, archive, screen);
    if (dual) {
      await page.locator('#slots button[data-slot="T1-1"]').click();
      await expect(page.locator("#recStep")).toContainText("ขั้น 2", TIMEOUT);
      await page.evaluate(() => stream.getAudioTracks()[0].stop());
      await expect(page.locator("#boardNotice")).toContainText("กล้องหรือไมค์หยุดส่งข้อมูล", TIMEOUT);
      await boardCount(page, 7);
    }
    assert.deepEqual(errors, []);
    assert.deepEqual(webRequests, []);
    await context.close();

    // Folder autosave: accepted takes and session files are written as soon as they are accepted.
    const folderContext = await browser.newContext({ offline: true, acceptDownloads: true });
    await folderContext.addInitScript(fakeFolder);
    const folderPage = await folderContext.newPage();
    folderPage.on("dialog", dialog => dialog.accept());
    await newSession(folderPage, "N02", { folder: true, mode: "practice" });
    if (dual) await connectDisplay(folderPage);
    await testRecord(folderPage);
    await recordNext(folderPage);
    await review(folderPage);
    await folderPage.locator("#export").click();
    await expect(folderPage.locator("#exportState")).toContainText("ลงโฟลเดอร์", TIMEOUT);
    const written = await folderPage.evaluate(() => window.__written);
    const practiceZip = path.join(root, "N02_D071.zip");
    const bytes = await folderPage.evaluate(async () => Array.from(new Uint8Array(await window.__practiceZip.arrayBuffer())));
    fs.writeFileSync(practiceZip, Buffer.from(bytes));
    execFileSync("python", ["-B", "-m", "research.collector_intake", practiceZip, "--private-root", path.join(root, "practice"), "--allow-test"], { cwd: repo, stdio: "inherit" });
    for (const name of ["N02/video/N02_T1_01.webm", "N02/steps.csv", "N02/markers.csv", "N02/session.json", "N02_D071.zip"]) {
      assert.ok(written[name] > 0, name + " was not written: " + JSON.stringify(written));
    }
    await folderPage.locator("#newSpeaker").click();
    // D-075: the main set takes N01-N30; N31 is refused before the consent step.
    await folderPage.goto(pageUrl);
    await folderPage.locator("#start").click();
    await folderPage.locator("#split").selectOption("main");
    await folderPage.locator("#speaker").fill("N31");
    await folderPage.locator("input[name=team][value=no]").check();
    await folderPage.locator("#consent").check();
    if (dual) await folderPage.locator("#topic").selectOption(topicId);
    await folderPage.locator("#start").click();
    await expect(folderPage.locator("#notice")).toContainText("ชุดหลักใช้ N01–N30");
    await newSession(folderPage, "N30", { mode: "main" });
    await folderPage.reload();
    await folderPage.getByRole("button", { name: "ลบงาน N02 จากเบราว์เซอร์" }).click();
    await expect(folderPage.getByRole("button", { name: "ทำต่อ N30" })).toBeVisible();
    await expect(folderPage.getByRole("button", { name: "ทำต่อ N02" })).toHaveCount(0);
    await folderPage.getByRole("button", { name: "ลบงาน N30 จากเบราว์เซอร์" }).click();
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
