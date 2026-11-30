import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { test, expect, GUEST, finishedRound, newRound, openResult } from "./helpers";

/*
 * Screenshots of the five screens for thesis chapter 4 (sample data from contracts/mocks, not a real rehearsal).
 * Skipped in normal runs. To retake:
 *   PROMPTPRES_FIGURES_DIR=<folder> npx playwright test thesis-figures --project=dev
 * then lay the eight card_<code>.png files out with the vault's Tools/thesis_assets/compose_result_figures.py.
 */
const OUT = process.env.PROMPTPRES_FIGURES_DIR;
test.skip(!OUT, "set PROMPTPRES_FIGURES_DIR to write the thesis screenshots");

test("thesis chapter 4 screenshots", async ({ page, request }) => {
  mkdirSync(OUT!, { recursive: true });
  const shot = (name: string, fullPage = true) => page.screenshot({ path: join(OUT!, name), fullPage });
  // parts that appear when scrolled into view stay hidden in a full-page capture unless the page was scrolled once
  const settle = async () => {
    await page.evaluate(async () => {
      for (let y = 0; y < document.documentElement.scrollHeight; y += 400) { window.scrollTo(0, y); await new Promise((r) => setTimeout(r, 80)); }
      window.scrollTo(0, 0);
    });
    await page.waitForTimeout(800);
  };
  await page.setViewportSize({ width: 1280, height: 900 });

  await page.goto("/login");
  await expect(page.getByRole("button", { name: GUEST })).toBeVisible();
  await shot("ch4_01_login.png");

  await finishedRound(request, "partial");
  const second = await finishedRound(request);
  await request.post(`/browser-rubric/${second}`);          // sample result shown as rubric v0.9
  await page.goto("/");
  await expect(page.getByRole("region", { name: "แนวโน้มผลการฝึกซ้อมข้ามรอบ" })).toBeVisible();
  await settle();
  await shot("ch4_02_history_trend.png");

  await page.goto("/new");
  await page.getByRole("radiogroup", { name: "คุณจะนำเสนออะไร" }).getByRole("radio", { name: /สอบป้องกันโครงงาน/ }).click();
  await page.getByRole("button", { name: "ไปตั้งหัวข้อ", exact: true }).click();
  await expect(page.getByLabel("ชื่อหัวข้อที่ 5", { exact: true })).toBeVisible();
  await settle();
  await shot("ch4_03_new_session_topics.png");

  await page.goto(`/sessions/${await newRound(request)}/video`);
  await page.getByRole("button", { name: "เปิดกล้อง", exact: true }).click();
  await expect(page.getByLabel("ภาพจากกล้อง")).toBeVisible();
  await page.waitForTimeout(3000);                       // let the automatic room checks settle
  await shot("ch4_04_record_checklist.png");

  // The test API squeezes every time into its 5-second test clip. The result figures show the contract sample
  // as it is (a 10:42 clip, target 10:00), so clip length, evidence times, T1 and the coach agree with each other.
  const sample = JSON.parse(readFileSync(new URL("../../contracts/mocks/result_ok.json", import.meta.url), "utf-8"));
  // spoken order 1, 3, 2, 4 gives the sample's Kendall's tau of 0.67 (one swapped pair of six)
  [sample.topics[1].first_mention_s, sample.topics[2].first_mention_s] = [sample.topics[2].first_mention_s, sample.topics[1].first_mention_s];
  sample.coach.items = [
    { kind: "strength", code: "S1", text: "ความเร็วการพูดอยู่ในช่วงแนะนำตลอดการนำเสนอ", cite_s: [] },
    { kind: "focus", code: "N1", text: "มือนิ่งนาน 35 วินาทีที่ [1:00] ลองใช้มือชี้ประกอบเมื่อเปลี่ยนประเด็น", cite_s: [60.0] },
    { kind: "focus", code: "S2", text: "หยุดเงียบ 4.2 วินาทีที่ [3:03] เตรียมประโยคเชื่อมหัวข้อไว้ล่วงหน้า", cite_s: [183.0] },
    { kind: "plan", code: null, text: "ซ้อมช่วงเปลี่ยนหัวข้อ 2 รอบ แล้วอัดใหม่", cite_s: [] },
  ];
  await page.route(`**/api/sessions/${second}/result`, async (route) => {
    const served = await (await route.fetch()).json();
    const { session_id, created_at, versions, video_url } = served;
    await route.fulfill({ json: { ...sample, session_id, created_at, versions, video_url } });
  });
  await openResult(page, second);
  // Wait for the transcript request to settle so the capture never shows its loading text.
  await expect(page.locator("[data-transcript] [role=status]")).toHaveCount(0);
  await page.locator("video").first().evaluate((v: HTMLVideoElement) => v.readyState >= 2 ||
    new Promise((done) => v.addEventListener("loadeddata", done, { once: true })));
  // The result figures are cut by element, never by pixel position, so a layout change cannot shift them:
  // steps 1-2 (goal, result), step 3 (next step), then every criterion card on its own for the card figures.
  await page.setViewportSize({ width: 1280, height: await page.evaluate(() => document.documentElement.scrollHeight) });
  const between = async (first: string, last: string, name: string) => {
    const clip = await page.evaluate(([a, b]) => {
      const top = document.querySelector(a)!.getBoundingClientRect(), end = document.querySelector(b)!.getBoundingClientRect();
      const x = Math.max(0, Math.min(top.left, end.left) - 16), y = top.top + window.scrollY - 16;
      return { x, y, width: Math.max(top.right, end.right) + 16 - x, height: end.bottom + window.scrollY + 16 - y };
    }, [first, last]);
    await page.screenshot({ path: join(OUT!, name), fullPage: true, clip });
  };
  await between("#step-goal", "#step-result", "ch4_05_result_overview.png");
  await between("#step-next", "#step-next", "ch4_06_result_next.png");
  for (const code of ["C1", "C2", "S1", "S2", "S3", "N1", "N2", "T1"]) {
    await page.locator(`[data-criterion="${code}"]`).screenshot({ path: join(OUT!, `card_${code}.png`) });
  }
});
