import type { Page } from "@playwright/test";
import { test, expect, card, finishedRound, openResult, seenReveal } from "./helpers";

// What a page shows must not wait for the visitor to scroll (owner, 4 Dec 2026). The level tab, then the measured
// values (0.0 until a card was scrolled to), bars, needles and list rows that faded in on view showed nothing, or a
// wrong value, in a full-page capture, in print and to a screen reader. The suite runs with reduced motion, which
// hid this, so these tests turn motion back on.
test.beforeEach(async ({ page }) => { await page.emulateMedia({ reducedMotion: "no-preference" }); });

/** Size, opacity, stroke and own text of every element in `scope`, so anything still waiting to grow, fade in, draw
 *  or count up shows as a difference. Position is left out: it changes with scrolling. P'Pre is left out too: it
 *  moves all the time (a looping wave or sway), whether or not the page was scrolled, and so does a spinning
 *  "still analysing" icon (another test's round can be mid-analysis: dev-mode tests share one account). */
const look = (page: Page, scope: string) => page.locator(scope).evaluateAll((roots) => roots.map((root) =>
  [root, ...root.querySelectorAll("*")].filter((el) => !el.closest("[data-pose], .animate-spin")).map((el) => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    const text = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent?.trim()).join("");
    return `${el.tagName} ${Math.round(r.width)}x${Math.round(r.height)} o${s.opacity} ${s.strokeDasharray}/${s.strokeDashoffset} ${el.getAttribute("transform") ?? ""} ${text}`;
  }).join("\n")));

/** Look at `scope` before any scrolling, scroll down the whole page in half-screen steps, look again: both must be
 *  the same. */
async function sameBeforeScrolling(page: Page, scope: string) {
  await page.waitForTimeout(1500);                                     // what animates on page load has finished
  const before = await look(page, scope);
  const { height, step } = await page.evaluate(() => ({ height: document.documentElement.scrollHeight, step: Math.round(innerHeight / 2) }));
  for (let y = 0; y <= height; y += step) { await page.evaluate((top) => window.scrollTo(0, top), y); await page.waitForTimeout(60); }
  await page.waitForTimeout(1500);
  const after = await look(page, scope);
  expect(before.length, `${scope} found`).toBeGreaterThan(0);
  before.forEach((b, i) => {
    const lines = b.split("\n"), now = after[i].split("\n");
    expect(lines.filter((line, k) => line !== now[k]).slice(0, 5), `${scope} #${i} changed once scrolled to`).toEqual([]);
  });
}

test("result cards show their real values, bars and needles without being scrolled to", async ({ page, request }) => {
  const id = await finishedRound(request);
  await openResult(page, id);
  // the strips turn into buttons once the video can be played: wait for that first, it is not a scroll effect
  await expect(card(page, "S2").getByRole("toolbar")).toHaveCount(1);
  await sameBeforeScrolling(page, "[data-criterion]");
  await sameBeforeScrolling(page, "[data-focus]");
});

test("the radar and the home round list are drawn without being scrolled to", async ({ page, request }) => {
  test.slow();   // three pages, each looked at twice around a full scroll: over 30 s on a busy CI runner (main, 11 Dec)
  const a = await finishedRound(request), b = await finishedRound(request);
  await seenReveal(page, a, b);
  // Dev-mode tests share one account, so rounds other tests add meanwhile would change the list and the stage
  // lights between the two looks. Keep the first round list for this test: only scrolling may change the page.
  let rounds: unknown;
  await page.route("**/api/sessions", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    rounds ??= await (await route.fetch()).json();
    await route.fulfill({ json: rounds });
  });
  await page.setViewportSize({ width: 1280, height: 600 });
  await page.goto("/");
  await expect(page.locator("main [data-session]").first()).toBeVisible();
  await sameBeforeScrolling(page, "main");
  await page.goto(`/compare?a=${a}&b=${b}`);
  await expect(page.locator("main li").first()).toBeVisible();
  await sameBeforeScrolling(page, "main");
  await page.goto(`/sessions/${b}`);
  await expect(page.locator("[data-criterion]")).toHaveCount(8);
  await sameBeforeScrolling(page, 'svg[role="img"][aria-label^="กราฟเรดาร์"]');
});
