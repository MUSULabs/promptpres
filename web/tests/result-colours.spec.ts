import type { Page } from "@playwright/test";
import { test, expect, card, clipped, finishedRound, noSideScroll, onlyDone, openResult, videoClock } from "./helpers";

// Result colours (owner, 30 Nov 2026): 4 จุดแข็ง green · 3 ใช้ได้ blue · 2 ควรปรับ orange · 1 ดูก่อน coral, always with the
// number and the word; step 3 "ก้าวต่อไป" names what to fix first (the first one as a spotlight); cards are grouped by skill.
// Fixture levels: C1 3 · C2 3 · S1 4 · S2 3 · S3 4 · N1 1 · N2 4 · T1 3; the coach's focus items are N1 then S2.

const WORD: Record<string, string> = { "1": "ดูก่อน", "2": "ควรปรับ", "3": "ใช้ได้", "4": "จุดแข็ง" };

/** Serve this round's result with changes (no coach, other levels) without touching the stored result. */
async function patchResult(page: Page, id: string, change: (r: { coach: unknown; criteria: { code: string; level: number | null }[]; topics: unknown[] }) => void) {
  await page.route(`**/api/sessions/${id}/result`, async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    change(json);
    await route.fulfill({ response, json });
  });
}

const setLevels = (levels: Record<string, number>) => (r: { coach: unknown; criteria: { code: string; level: number | null }[] }) => {
  r.coach = null;
  for (const c of r.criteria) if (levels[c.code] != null) c.level = levels[c.code];
};

test("the board lists the lowest-level analysed criterion first, and opens its card", async ({ page, request }) => {
  const id = await finishedRound(request);
  await patchResult(page, id, setLevels({ S3: 2 }));                 // no coach: the board orders by level alone
  await openResult(page, id);
  const fix = page.getByRole("region", { name: "สิ่งที่ควรปรับ" });
  const rows = fix.locator("[data-board-row]");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toHaveAttribute("data-board-row", "N1");
  await expect(rows.nth(0)).toContainText("ดูก่อน");
  await expect(rows.nth(1)).toHaveAttribute("data-board-row", "S3");
  await expect(rows.nth(1)).toContainText("ควรปรับ");
  await expect(rows.nth(0).locator("[data-board-reading]")).not.toBeEmpty();
  // strengths without a coach = the level-4 criteria
  await expect(page.getByRole("region", { name: "สิ่งที่ทำได้ดี" }).locator("[data-board-row]")).toHaveCount(2);   // S1, N2

  await rows.nth(0).getByRole("button", { name: /^เปิดการ์ด/ }).click();
  const toggle = card(page, "N1").locator("button[aria-expanded]").first();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(toggle).toBeFocused();
  await expect(card(page, "N1")).toBeInViewport();
  // "ดูหลักฐาน" appears once the video can play, and jumps it to the first evidence (fixture: 0:02)
  const now = await videoClock(page);
  await rows.nth(0).getByRole("button", { name: /^ดูหลักฐาน ท่าทางมือ ที่ 0:02/ }).click();
  await expect.poll(now).toBeGreaterThanOrEqual(2);
});

test("the coach's focus items come first on the board", async ({ page, request }) => {
  const id = await finishedRound(request);
  await openResult(page, id);
  const rows = page.getByRole("region", { name: "สิ่งที่ควรปรับ" }).locator("[data-board-row]");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toHaveAttribute("data-board-row", "N1");
  await expect(rows.nth(1)).toHaveAttribute("data-board-row", "S2");
  // the coach picked a level-3 card: under "ควรปรับก่อน" it says it is the coach's pick, the badge keeps the level
  await expect(rows.nth(1)).toHaveAttribute("data-level", "3");
  await expect(rows.nth(1).locator("[data-coach-pick]")).toHaveText("โค้ชแนะนำให้ลอง");
  await expect(rows.nth(1)).not.toContainText("ใช้ได้");
});

test("with nothing at level 1–2 the board says so plainly", async ({ page, request }) => {
  const id = await finishedRound(request);
  await patchResult(page, id, setLevels({ N1: 3 }));
  await openResult(page, id);
  const fix = page.getByRole("region", { name: "สิ่งที่ควรปรับ" });
  await expect(fix.locator("[data-board-row]")).toHaveCount(0);
  await expect(fix).toContainText("รอบนี้ไม่มีเกณฑ์ที่ต้องรีบปรับ");
});

test("the page reads goal, result, next step, then the detail grouped by the four skills", async ({ page, request }) => {
  const id = await finishedRound(request, "partial");               // C2 unanalysable
  await openResult(page, id);
  const ids = await page.locator("#step-goal, #step-result, #step-next, #result-criteria-section, #evidence").evaluateAll((els) => els.map((el) => el.id));
  expect(ids).toEqual(["step-goal", "step-result", "step-next", "result-criteria-section", "evidence"]);
  await expect(page.locator('#step-result [data-shape="now"]')).toHaveCount(1);          // the radar sits in step 2 (thesis ch1 §1.3.4)
  await expect(page.locator("[data-skill-group]")).toHaveCount(4);
  const codes = await page.locator("[data-criterion]").evaluateAll((els) => els.map((el) => el.getAttribute("data-criterion")));
  expect(codes).toEqual(["C1", "C2", "S1", "S2", "S3", "N1", "N2", "T1"]);
  // the step nav jumps, marks where you are, and moves keyboard focus into the step
  const nav = page.getByRole("navigation", { name: "ส่วนของหน้าผล" });
  await nav.getByRole("link", { name: /ก้าวต่อไป/ }).press("Enter");
  await expect(nav.getByRole("link", { name: /ก้าวต่อไป/ })).toHaveAttribute("aria-current", "location");
  await expect(page.locator("#step-next")).toBeFocused();
  await expect(page.getByRole("heading", { name: "ก้าวต่อไป" })).toBeInViewport();
  // "เปิดข้อเสนอแนะรายเกณฑ์" lands with the cards' heading below the header and the sticky nav, not under them
  await page.getByRole("link", { name: "เปิดข้อเสนอแนะรายเกณฑ์" }).click();
  const navBottom = await nav.evaluate((el) => el.getBoundingClientRect().bottom);
  const headTop = await page.getByRole("heading", { name: "เจาะลึกทีละเกณฑ์" }).evaluate((el) => el.getBoundingClientRect().top);
  expect(headTop).toBeGreaterThanOrEqual(navBottom);
});

test("the time gauge turns to the measured time and names its zones; a card with nothing to draw uses its full width", async ({ page, request }) => {
  const id = await finishedRound(request);
  let target: number | null = 4;                                     // fixture speaks 3 s: 25% short of 4 s
  await page.route(`**/api/sessions/${id}/result`, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), target_duration_s: target } });
  });
  await openResult(page, id);
  const needle = card(page, "T1").locator("[data-angle]");
  await needle.scrollIntoViewIfNeeded();
  await expect(needle).toHaveAttribute("data-angle", "-75");
  await expect(needle).toHaveAttribute("data-drawn", "-75", { timeout: 8_000 });   // the needle really moved there
  await expect(card(page, "T1").locator("[data-gauge-legend]")).toContainText("ระดับ 4 จุดแข็ง");
  await expect(card(page, "T1").locator("[data-card-body]")).toHaveAttribute("data-card-body", "viz");
  // no target: nothing to draw, so the text side takes the whole card
  target = null;
  await page.reload();
  await expect(card(page, "T1").locator("[data-card-body]")).toHaveAttribute("data-card-body", "text");
});

test("the first thing to fix is a spotlight with its evidence across the clip", async ({ page, request }) => {
  const id = await finishedRound(request);
  await openResult(page, id);
  const spot = page.locator("[data-spotlight]");
  await expect(spot).toHaveCount(1);
  await expect(spot).toHaveAttribute("data-board-row", "N1");
  await expect(spot.getByRole("toolbar", { name: /^หลักฐาน \d+ จุด/ })).toBeVisible();
  await expect(spot.getByRole("button", { name: /^ดูหลักฐาน/ })).toBeVisible();
  await expect(spot.getByRole("button", { name: /^เปิดการ์ด/ })).toBeVisible();
  // the time gauge needle turns around its hub: fixture speaks 3 s of a 15-minute target, so it rests fully left
  await expect(card(page, "T1").locator("[data-angle]")).toHaveAttribute("data-angle", "-90");
  // no threshold numbers on the speaking-rate ruler (the band is drawn, never printed as "3–5")
  await expect(card(page, "S1")).toContainText("ช่วงที่ฟังสบาย");
  await expect(card(page, "S1")).not.toContainText(/\d\s*–\s*\d/);
});

test("the compare row says why there is nothing to compare, and a first round shows no empty boxes", async ({ page, request }) => {
  const id = await finishedRound(request);
  await onlyDone(page, id);                                          // this is the only finished round
  await openResult(page, id);
  await expect(page.locator('[data-compare-state="first"]')).toContainText("รอบนี้เป็นรอบแรก");
  await expect(page.locator("[data-box]")).toHaveCount(0);
  await expect(page.locator("[data-compare]")).not.toContainText("รุ่นที่เทียบกันได้");
});

test("the order picture compares only clearly explained topics and marks only lines that really cross", async ({ page, request }) => {
  const id = await finishedRound(request);
  let order: Record<string, [string, number | null]> = {};
  await page.route(`**/api/sessions/${id}/result`, async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    for (const t of json.topics) if (order[t.order]) [t.coverage, t.first_mention_s] = order[t.order];
    await route.fulfill({ response, json });
  });
  const lines = () => card(page, "C1").locator("[data-order-line]");
  const swapped = () => card(page, "C1").locator("[data-swapped]");
  // topic 2 skipped, the rest in plan order: nothing is out of order
  order = { 1: ["clear", 10], 2: ["not_mentioned", null], 3: ["clear", 30], 4: ["clear", 40], 5: ["not_mentioned", null] };
  await openResult(page, id);
  await expect(lines()).toHaveCount(3);
  await expect(swapped()).toHaveCount(0);
  await expect(card(page, "C1").locator("[data-not-counted]")).toContainText("ไม่นับ 2 หัวข้อ");
  // a brief topic said early is not compared (C1 counts clear topics only); 3 before 2 is the one real swap
  order = { 1: ["clear", 10], 2: ["clear", 40], 3: ["clear", 30], 4: ["brief", 5], 5: ["clear", 50] };
  await page.reload();
  await expect(lines()).toHaveCount(4);
  expect(await swapped().evaluateAll((els) => els.map((el) => el.getAttribute("data-order-line")).sort())).toHaveLength(2);
});

test("long real topic titles stay inside the order picture at every width", async ({ page, request }) => {
  // the fixture's topics are short; a real report has titles like these (owner's screenshot, 4 Dec 2026)
  const titles = ["ความเป็นมาและความสำคัญของปัญหา", "แนวคิดและหลักการของ PromptPre's", "เกณฑ์การวิเคราะห์ 8 เกณฑ์ใน 4 ด้าน",
    "สถาปัตยกรรมข้อเสนอแนะ 3 ชั้น", "การออกแบบระบบ PromptPre's", "ขั้นตอนการพัฒนา การทดสอบซอฟต์แวร์ และการประเมินผลระบบ",
    "ผลการดำเนินงานและการประเมินระบบ", "สรุปผลการดำเนินงาน อภิปรายผล และข้อเสนอแนะ"];
  const first = [10, 60, 200, null, 150, 300, 500, 600];             // topic 4 brief (not compared); 5 before 3
  const id = await finishedRound(request);
  await patchResult(page, id, (r) => {
    r.topics = titles.map((title, i) => ({ id: `t${i + 1}`, title, order: i + 1, coverage: first[i] == null ? "brief" : "clear",
      first_mention_s: first[i], evidence_quote: null }));
  });
  await openResult(page, id);
  const c1 = card(page, "C1");
  await expect(c1.locator("[data-order-line]")).toHaveCount(7);
  await expect(c1.locator("[data-swapped]")).toHaveCount(2);         // 3 and 5
  const chip = c1.locator('[data-spoken="5"] span[aria-hidden]');
  for (const width of [360, 768, 1125, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await expect.poll(() => clipped(page, "[data-criterion]"), { message: `cards at ${width}px` }).toEqual([]);
    // a narrow card names the spoken order by number only; a wide one keeps the titles
    if (width === 360) await expect(chip).toBeVisible();
    if (width === 1440) await expect(chip).toBeHidden();
  }
  await noSideScroll(page, [360, 768, 1125, 1440]);
  // the opened card spans both columns and still holds everything
  await c1.locator("button[aria-expanded]").first().click();
  await expect.poll(() => clipped(page, "[data-criterion]")).toEqual([]);
});

test("an older round's plan keeps its own ticks and never clears the newest round's", async ({ page, request }) => {
  const older = await finishedRound(request);
  const newer = await finishedRound(request);
  const goal = (p: Page) => p.getByRole("region", { name: "เป้าหมายรอบถัดไป" }).getByRole("checkbox").first();
  await openResult(page, newer);
  await goal(page).check({ force: true });                           // the box is visually hidden behind its label
  await openResult(page, older);
  await expect(goal(page)).not.toBeChecked();
  await goal(page).check({ force: true });
  await openResult(page, newer);
  await expect(goal(page)).toBeChecked();
  await openResult(page, older);
  await expect(goal(page)).toBeChecked();
});

test("a round where nothing could be analysed does not read as nothing to fix", async ({ page, request }) => {
  const id = await finishedRound(request);
  await patchResult(page, id, (r) => {
    r.coach = null;
    for (const c of r.criteria as { level: number | null; status?: string; reason?: string | null; feedback_id?: string | null }[]) {
      c.level = null; c.status = "unanalyzable"; c.reason = "ไม่พบเสียงพูดในคลิป"; c.feedback_id = null;
    }
  });
  await openResult(page, id);
  const fix = page.getByRole("region", { name: "สิ่งที่ควรปรับ" });
  await expect(fix.locator("[data-board-empty]")).toHaveAttribute("data-board-empty", "none-analysed");
  await expect(fix).toContainText("รอบนี้วิเคราะห์ไม่ได้ทุกเกณฑ์");
  await expect(fix).not.toContainText("ไม่มีเกณฑ์ที่ต้องรีบปรับ");
  await expect(page.getByRole("region", { name: "สิ่งที่ทำได้ดี" })).toContainText("ยังไม่มีเกณฑ์ที่วิเคราะห์ได้");
});

test("a card shows every value that sets its level; an unanalysable card has nothing to expand", async ({ page, request }) => {
  const id = await finishedRound(request, "partial");               // C2 unanalysable
  await openResult(page, id);
  // S2's level is the lower of pauses per minute and the longest pause: both are on the card face
  const face = card(page, "S2").locator("[data-card-body]");
  await expect(face).toContainText("หยุดยาว");
  await expect(face).toContainText("หยุดนานสุด");
  const c2 = card(page, "C2");
  await expect(c2.locator("button[aria-expanded]")).toHaveCount(0);
  await page.getByRole("region", { name: "แผนที่ทักษะ" }).locator('[data-outcome="C2"]').click();
  await expect(c2).toBeFocused();
});

test("every card shows its level word and colour; unanalysable stays a dashed ?", async ({ page, request }) => {
  const id = await finishedRound(request, "partial");
  await openResult(page, id);
  for (const c of await page.locator("[data-criterion]").all()) {
    const level = await c.getAttribute("data-level");
    if (level === "na") continue;
    await expect(c.locator("[data-level-word]")).toHaveText(WORD[level!]);
    await expect(c.getByRole("img", { name: `ระดับ ${level} จาก 4` })).toBeVisible();
  }
  // the coral stripe on the level-1 card (colour plus word, never colour alone)
  expect(await card(page, "N1").locator("[data-stripe]").evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgb(255, 77, 94)");

  const c2 = card(page, "C2");
  await expect(c2).toHaveAttribute("data-level", "na");
  await expect(c2.locator("[data-level-word]")).toHaveCount(0);
  await expect(c2.locator("[data-stripe]")).toHaveCount(0);
  const badge = c2.locator('[data-badge="na"]');
  await expect(badge).toBeVisible();
  expect(await badge.evaluate((el) => getComputedStyle(el).borderStyle)).toBe("dashed");
  expect(await c2.evaluate((el) => getComputedStyle(el).borderStyle)).toBe("dashed");
  await expect(page.getByRole("region", { name: "แผนที่ทักษะ" }).getByRole("button", { name: /^ความครอบคลุม/ })).toContainText("?");
});

test("every level tab is drawn at once, also on cards below the screen, and never moves", async ({ page, request }) => {
  // A tab that waited to be scrolled into view showed on some cards and not others (owner, 4 Dec 2026).
  // The suite runs with reduced motion, which hid that, so this test turns motion back on.
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const id = await finishedRound(request, "partial");
  await openResult(page, id);
  const tabs = await page.locator("[data-criterion], [data-focus]").evaluateAll((els) => els.map((el) => {
    const tab = el.querySelector(":scope > [data-stripe]");
    const r = tab?.getBoundingClientRect();
    return { el: el.getAttribute("data-criterion") ?? `focus ${el.getAttribute("data-focus")}`, level: el.getAttribute("data-level"),
      size: r ? Math.round(Math.min(r.width, r.height)) : 0, transform: tab ? getComputedStyle(tab).transform : "no tab",
      below: el.getBoundingClientRect().top > innerHeight };
  }));
  expect(tabs.some((t) => t.below), "some cards start below the screen").toBe(true);
  for (const t of tabs) {
    if (t.level === "na") expect(t.transform, t.el).toBe("no tab");
    else expect([t.el, t.size, t.transform]).toEqual([t.el, 4, "none"]);
  }
});
