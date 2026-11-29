import { test, expect, noSideScroll } from "./helpers";

// /new step 1: "what are you presenting" cards (a radio group) set the time and draft topics; the time has one − / + stepper.

const cards = (page: import("@playwright/test").Page) => page.getByRole("radiogroup", { name: "คุณจะนำเสนออะไร" });
const minutes = (page: import("@playwright/test").Page) => page.getByLabel("เวลาเป้าหมายในการนำเสนอ (นาที)");

test("picking the project defense sets 15 minutes and drafts its 5 topics", async ({ page }) => {
  await page.goto("/new?min=10");
  await expect(minutes(page)).toHaveValue("10");
  const defense = cards(page).getByRole("radio", { name: "สอบป้องกันโครงงาน", exact: true });
  await defense.click();
  await expect(defense).toHaveAttribute("aria-checked", "true");
  await expect(cards(page).getByRole("radio", { checked: true })).toHaveCount(1);
  await expect(minutes(page)).toHaveValue("15");
  await page.getByRole("button", { name: "ไปตั้งหัวข้อ", exact: true }).click();
  await expect(page.getByLabel("ชื่อหัวข้อที่ 1", { exact: true })).toHaveValue("ที่มาของปัญหาและวัตถุประสงค์");
  await expect(page.getByLabel("ชื่อหัวข้อที่ 5", { exact: true })).toHaveValue("สรุปผล ข้อจำกัด และข้อเสนอแนะ");
});

test("a short pitch sets 5 minutes with no draft topics, custom keeps the time", async ({ page }) => {
  await page.goto("/new");
  await cards(page).getByRole("radio", { name: "สอบป้องกันโครงงาน", exact: true }).click();
  await cards(page).getByRole("radio", { name: "พิตช์ไอเดียสั้น" }).click();
  await expect(minutes(page)).toHaveValue("5");
  await minutes(page).fill("7");
  await cards(page).getByRole("radio", { name: "กำหนดเอง" }).click();
  await expect(cards(page).getByRole("radio", { name: "กำหนดเอง" })).toHaveAttribute("aria-checked", "true");
  await expect(minutes(page)).toHaveValue("7");
  await page.getByRole("button", { name: "ไปตั้งหัวข้อ", exact: true }).click();
  await expect(page.getByRole("button", { name: "เพิ่มหัวข้อเอง" })).toBeVisible();   // no template topics drafted
  await expect(page.getByLabel("ชื่อหัวข้อที่ 1", { exact: true })).toHaveCount(0);
});

test("the − / + stepper moves the time by half a minute and stops at the limits with a reason", async ({ page }) => {
  await page.goto("/new");
  const plus = page.getByRole("button", { name: /^เพิ่มเวลา/ });
  const minus = page.getByRole("button", { name: /^ลดเวลา/ });
  await expect(minutes(page)).toHaveValue("15");
  await plus.click();
  await expect(minutes(page)).toHaveValue("15.5");
  await minus.click();
  await minus.click();
  await expect(minutes(page)).toHaveValue("14.5");
  await minutes(page).fill("1");
  await expect(minus).toBeDisabled();
  await expect(minus).toHaveAttribute("title", "ตั้งได้สั้นสุด 1 นาที");
  await minutes(page).fill("30");
  await expect(plus).toBeDisabled();
  await expect(plus).toHaveAccessibleName(/ยาวสุด 30 นาที/);
  await minus.click();
  await expect(minutes(page)).toHaveValue("29.5");
});

test("arrow keys move between the cards and choose them", async ({ page }) => {
  await page.goto("/new");
  const radios = cards(page).getByRole("radio");
  await expect(radios.first()).toHaveAttribute("tabindex", "0");
  await radios.first().focus();
  await page.keyboard.press("ArrowRight");
  await expect(radios.nth(1)).toBeFocused();
  await expect(radios.nth(1)).toHaveAttribute("aria-checked", "true");
  await expect(minutes(page)).toHaveValue("10");
  await page.keyboard.press("ArrowDown");
  await expect(radios.nth(2)).toBeFocused();
  await expect(minutes(page)).toHaveValue("15");
  await page.keyboard.press("End");
  await expect(cards(page).getByRole("radio", { name: "กำหนดเอง" })).toBeFocused();
  await page.keyboard.press("ArrowLeft");
  await expect(cards(page).getByRole("radio", { name: "พิตช์ไอเดียสั้น" })).toHaveAttribute("aria-checked", "true");
  await expect(minutes(page)).toHaveValue("5");
  // one Tab stop for the group: Tab leaves it for the time section's help button
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "เวลานี้ใช้ตรวจอะไร" })).toBeFocused();
});

test("no horizontal scroll at 320 px", async ({ page }) => {
  await page.goto("/new");
  await expect(cards(page)).toBeVisible();
  await noSideScroll(page, [320, 375, 1280]);
});
