import { test, expect, noSideScroll } from "./helpers";

/* Public reading pages (/about, /how, /help, /privacy) share one layout: a short navy hero, a numbered table of
   contents (a list from lg up, a sticky chip row below lg) and the page as one article card. */

const PAGES = ["/about", "/how", "/help", "/privacy"];

test("below lg the table of contents is a chip row that stays under the header", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/about");
  const chips = page.locator("[data-toc-chips]");
  await expect(chips).toBeVisible();
  await expect(page.locator("[data-toc-list]")).toBeHidden();
  await expect(chips.getByRole("link").first()).toBeVisible();
  await expect(chips.getByRole("link").first()).toHaveAttribute("aria-current", "location");
  await page.mouse.wheel(0, 1500);
  await expect.poll(async () => (await chips.boundingBox())?.y).toBe(64);   // stuck right under the 64 px header
});

for (const width of [375, 1280]) {
  test(`clicking a table-of-contents item scrolls to its section (${width} px)`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/privacy");
    const toc = page.locator(width < 1024 ? "[data-toc-chips]" : "[data-toc-list]");
    const item = toc.locator('a[data-toc="cookie"]');
    await item.click();
    await expect(page).toHaveURL(/\/privacy#cookie$/);
    await expect.poll(async () => Math.round((await page.locator("#cookie").boundingBox())!.y)).toBeLessThan(160);
    await expect.poll(async () => (await page.locator("#cookie").boundingBox())!.y).toBeGreaterThan(40);
    await expect(item).toHaveAttribute("aria-current", "location");
    await expect(page.locator("#cookie h2")).toBeFocused();
  });
}

test("help FAQ is a details accordion that opens and closes", async ({ page }) => {
  await page.goto("/help");
  const first = page.locator("[data-faq] details").first();
  const question = first.locator("summary");
  const answer = first.locator("p");
  await expect(answer).toBeHidden();
  await question.click();
  await expect(first).toHaveAttribute("open", "");
  await expect(answer).toBeVisible();
  await question.click();
  await expect(first).not.toHaveAttribute("open", "");
  await expect(answer).toBeHidden();
  // keyboard too: the summary is focusable and Enter toggles it
  await question.focus();
  await page.keyboard.press("Enter");
  await expect(answer).toBeVisible();
  // the search filters the questions
  await page.getByLabel("ค้นหาคำถาม").fill("ไฟเวที");
  await expect(page.locator("[data-faq] details")).toHaveCount(1);
});

test("content pages fit 320-1440 px without sideways scrolling", async ({ page }) => {
  for (const path of PAGES) await test.step(path, async () => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(path);
    await expect(page.locator("#main-content article")).toBeVisible();
    await page.waitForLoadState("networkidle");
    await noSideScroll(page, [320, 375, 768, 1024, 1280, 1440]);
  });
});
