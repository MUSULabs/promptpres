import type { Page } from "@playwright/test";
import { test, expect, card, finishedRound, openResult, videoClock } from "./helpers";

// Result colours (owner, 30 Nov 2026): 4 จุดแข็ง green · 3 ใช้ได้ blue · 2 ควรปรับ orange · 1 ดูก่อน coral, always with the
// number and the word; the "ดูตรงนี้ก่อน" board names what to fix first; cards sort lowest level first.
// Fixture levels: C1 3 · C2 3 · S1 4 · S2 3 · S3 4 · N1 1 · N2 4 · T1 3; the coach's focus items are N1 then S2.

const WORD: Record<string, string> = { "1": "ดูก่อน", "2": "ควรปรับ", "3": "ใช้ได้", "4": "จุดแข็ง" };

/** Serve this round's result with changes (no coach, other levels) without touching the stored result. */
async function patchResult(page: Page, id: string, change: (r: { coach: unknown; criteria: { code: string; level: number | null }[] }) => void) {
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

test("cards sort lowest level first, and the toggle puts them back by skill", async ({ page, request }) => {
  const id = await finishedRound(request, "partial");               // C2 unanalysable
  await openResult(page, id);
  const codes = () => page.locator("[data-criterion]").evaluateAll((els) => els.map((el) => el.getAttribute("data-criterion")));
  const order = page.getByRole("group", { name: "เรียงการ์ด" });
  await expect(order.getByRole("button", { name: "ระดับต่ำก่อน" })).toHaveAttribute("aria-pressed", "true");
  await expect.poll(codes).toEqual(["N1", "C1", "S2", "T1", "S1", "S3", "N2", "C2"]);
  await order.getByRole("button", { name: "ตามทักษะ" }).click();
  await expect(order.getByRole("button", { name: "ตามทักษะ" })).toHaveAttribute("aria-pressed", "true");
  await expect.poll(codes).toEqual(["C1", "C2", "S1", "S2", "S3", "N1", "N2", "T1"]);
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
