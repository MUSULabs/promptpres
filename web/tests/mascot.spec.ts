import type { Page } from "@playwright/test";
import { test, expect, finishedRound, openResult, seenReveal, uploadedRound } from "./helpers";

// P'Pre's arms came off the shoulder when they moved (owner, 4 Dec 2026): each arm turned around a point on the
// body's edge. Now every arm turns around a shoulder inside the body, and every hand sits outside it (a hand inside
// the body has the body's colour and disappears). Checked with motion on, over several frames of each loop.
test.beforeEach(async ({ page }) => { await page.emulateMedia({ reducedMotion: "no-preference" }); });

/** Shoulders outside the body or hands inside it, for every P'Pre on the page, at its current frame. */
const looseLimbs = (page: Page) => page.locator("[data-pose]").evaluateAll((figures) => figures.flatMap((figure) => {
  if (figure.getBoundingClientRect().width === 0) return [];           // not drawn (a hidden menu, or not laid out yet)
  const torso = figure.querySelector<SVGGeometryElement>("[data-torso]");
  if (!torso) return [`${figure.getAttribute("data-pose")}: no body`];
  const inside = (el: SVGGraphicsElement, x: number, y: number) =>
    torso.isPointInFill(new DOMPoint(x, y).matrixTransform(el.getScreenCTM()!).matrixTransform(torso.getScreenCTM()!.inverse()));
  return [...figure.querySelectorAll<SVGGElement>("[data-arm]")].flatMap((arm) => {
    const [x, y] = arm.dataset.shoulder!.split(" ").map(Number);
    const hand = arm.querySelector<SVGGElement>("[data-hand]")!;
    const name = `${figure.getAttribute("data-pose")} ${arm.dataset.arm} arm`;
    return [...(inside(arm, x, y) ? [] : [`${name}: shoulder outside the body`]), ...(inside(hand, 0, 0) ? [`${name}: hand inside the body`] : [])];
  });
}));

async function limbsStayOn(page: Page) {
  await expect(page.locator("[data-pose]").first()).toBeVisible();
  for (let frame = 0; frame < 6; frame++) {
    expect(await looseLimbs(page), `frame ${frame}`).toEqual([]);
    await page.waitForTimeout(180);
  }
  return page.locator("[data-pose]").evaluateAll((figures) => figures.map((f) => f.getAttribute("data-pose")!));
}

test("P'Pre's arms stay on the body and the hands stay visible, in every pose the pages use", async ({ page, request }) => {
  test.setTimeout(90_000);
  const a = await finishedRound(request), b = await finishedRound(request), waiting = await uploadedRound(request);
  expect((await request.post(`/browser-test/${waiting}/processing`)).ok()).toBeTruthy();
  await seenReveal(page, a, b);
  const seen = new Set<string>();
  await page.setViewportSize({ width: 1280, height: 900 });

  await page.goto(`/sessions/${waiting}`);                              // timing, with the stopwatch
  (await limbsStayOn(page)).forEach((p) => seen.add(p));
  await page.goto(`/compare?a=${a}&b=${b}`);                             // inspect, with the magnifier
  (await limbsStayOn(page)).forEach((p) => seen.add(p));
  await openResult(page, b);                                             // present, beside the coach's focus
  await page.getByRole("button", { name: "เล่นฉากเปิดผลอีกครั้ง" }).click();
  await expect(page.getByRole("dialog", { name: "ผลการซ้อมรอบนี้" })).toBeVisible();   // cheer, with the flag
  (await limbsStayOn(page)).forEach((p) => seen.add(p));
  await page.keyboard.press("Escape");
  await page.goto("/help");
  (await limbsStayOn(page)).forEach((p) => seen.add(p));

  for (const pose of ["timing", "inspect", "cheer", "present", "idle"]) expect([...seen], `pose ${pose} was checked`).toContain(pose);
});

test("each prop is held in a hand, and the opening scene holds the finish flag (not a trophy for every round)", async ({ page, request }) => {
  const id = await finishedRound(request);
  await openResult(page, id);
  await page.getByRole("button", { name: "เล่นฉากเปิดผลอีกครั้ง" }).click();
  const scene = page.getByRole("dialog", { name: "ผลการซ้อมรอบนี้" });
  await expect(scene.locator('[data-pose="cheer"] [data-prop="flag"]')).toHaveCount(1);
  await expect(scene.locator('[data-prop="trophy"]')).toHaveCount(0);
  const apart = await page.locator("[data-prop]").evaluateAll((props) => props.filter((p) => {
    const hand = p.closest("[data-hand]")?.querySelector(":scope > g:last-child")?.getBoundingClientRect(), box = p.getBoundingClientRect();
    return !hand || box.right < hand.left || hand.right < box.left || box.bottom < hand.top || hand.bottom < box.top;
  }).length);
  expect(apart).toBe(0);
});
