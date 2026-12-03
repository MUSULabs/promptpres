import { expect, test as base, type APIRequestContext, type Locator, type Page } from "@playwright/test";

/* Shared steps for the browser regressions. Rounds are created through the real API of the isolated test server
   (tests/browser_api.py); "/browser-test/{id}/processing|done|partial" moves a round on without a worker. */

export const GUEST = "ทดลองใช้งานทันที แบบ Guest ไม่ต้องสมัคร";
export const PASSWORD = "test-password-123";

/** Every test starts past the first-visit extras (home tour, cookie note); tests of those open them on purpose. */
export const test = base.extend({
  page: async ({ page }, use) => {
    await page.addInitScript(() => {
      try {
        if (!sessionStorage.getItem("pp-test-keep-tour")) localStorage.setItem("pp-v2-tour-done", "1");
        localStorage.setItem("pp-v2-cookie-seen", "1");
      } catch { /* storage blocked */ }
    });
    await use(page);
  },
});
export { expect };

export async function sample(request: APIRequestContext) {
  const response = await request.get("/browser-test/clip");
  expect(response.ok()).toBeTruthy();
  return { name: "test.webm", mimeType: "video/webm", buffer: await response.body() };
}

export async function newRound(request: APIRequestContext) {
  const response = await request.post("/api/sessions", { data: { target_duration_s: 900 } });
  expect(response.status()).toBe(201);
  return (await response.json()).session_id as string;
}

export async function uploadedRound(request: APIRequestContext) {
  const id = await newRound(request);
  const video = await sample(request);
  // Dev mode has one identity and the credit guard allows 2 waiting rounds per account, so a test running
  // in parallel can hold both places for a moment (429): wait for it to finish, as a user would.
  let status = 0;
  await expect.poll(async () => (status = (await request.post(`/api/sessions/${id}/video`, { multipart: { video } })).status()),
    { intervals: [250, 500, 1000], timeout: 15_000 }).not.toBe(429);
  expect(status).toBe(200);
  return id;
}

export async function finishedRound(request: APIRequestContext, outcome: "done" | "partial" = "done") {
  const id = await uploadedRound(request);
  expect((await request.post(`/browser-test/${id}/processing`)).ok()).toBeTruthy();
  expect((await request.post(`/browser-test/${id}/${outcome}`)).ok()).toBeTruthy();
  return id;
}

/** Mark rounds whose opening scene (and stage-lights moment) has already played, so the result shows at once. */
export async function seenReveal(page: Page, ...ids: string[]) {
  const mark = (list: string[]) => {
    try {
      const old = (localStorage.getItem("pp-v2-reveal-seen") ?? "").split(",").filter(Boolean);
      localStorage.setItem("pp-v2-reveal-seen", [...old, ...list].join(","));
    } catch { /* storage blocked */ }
  };
  await page.addInitScript(mark, ids);                                   // later page loads
  if (page.url().startsWith("http")) await page.evaluate(mark, ids);      // the page already open (in-app navigation)
}

/** Dev-mode tests share one account across workers, so "the newest finished round" depends on what other tests
 *  finished. Keep only these finished rounds in a round list (other statuses stay). */
export const keepDone = <T extends { session_id: string; status: string }>(rows: T[], keep: string[]) =>
  rows.filter((r) => r.status !== "done" || keep.includes(r.session_id));

/** Route the round list through keepDone, so the result reveal sees only these finished rounds. */
export async function onlyDone(page: Page, ...keep: string[]) {
  await page.route("**/api/sessions", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    try {
      const response = await route.fetch();
      await route.fulfill({ response, json: keepDone(await response.json(), keep) });
    } catch (error) {
      // the page refreshes its round list; a refresh still in flight when the test ends or the page reloads is not a failure
      if (!/Test ended|closed|disposed/.test(String(error))) throw error;   // also a reload mid-refresh
    }
  });
}

/** Flag set by the page if the result reveal ever mounts (window.revealSeenInPage). */
export async function watchReveal(page: Page) {
  await page.addInitScript(() => {
    new MutationObserver(() => {
      if (document.querySelector('[role="dialog"][aria-label="ผลการซ้อมรอบนี้"]')) Object.assign(window, { revealSeenInPage: true });
    }).observe(document, { childList: true, subtree: true });
  });
  return () => page.evaluate(() => !!(window as unknown as { revealSeenInPage?: boolean }).revealSeenInPage);
}

/** Open a finished round's result with the opening scene already seen. */
export async function openResult(page: Page, id: string) {
  await seenReveal(page, id);
  await page.goto(`/sessions/${id}`);
  await expect(page.locator("[data-criterion]")).toHaveCount(8);
}

export const card = (page: Page, code: string) => page.locator(`[data-criterion="${code}"]`);

/** Open (expand) a criterion card and return it. */
export async function openCard(page: Page, code: string) {
  const c = card(page, code);
  const toggle = c.locator("button[aria-expanded]").first();
  if (await toggle.getAttribute("aria-expanded") !== "true") await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  return c;
}

export async function videoClock(page: Page) {
  const video = page.getByLabel("วิดีโอการซ้อม", { exact: true });
  await expect.poll(() => video.evaluate((el: HTMLVideoElement) => el.readyState)).toBeGreaterThanOrEqual(1);
  await video.evaluate((el: HTMLVideoElement) => { el.pause(); el.currentTime = 0; });
  return () => video.evaluate((el: HTMLVideoElement) => el.currentTime);
}

/** Wait two frames: vw-based sizes settle on the next frame after the viewport changes. */
export const frames = (page: Page) => page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));

/** How many lines a block of text takes (after the web font has loaded). */
export async function lineCount(l: Locator) {
  await l.page().evaluate(() => document.fonts.ready);
  return l.evaluate((el) => Math.round(el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight)));
}

export async function noSideScroll(page: Page, widths = [360, 1440]) {
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    // A page busy with a video can still have its old width's styles a few frames after the resize (seen at 360 px:
    // the desktop sidebar padding was still applied two frames on, and gone 0.8 s later, 4 Dec 2026). So wait until
    // the layout has settled; something really cut off stays cut off and still fails after the wait.
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth), { message: `viewport ${width}px`, timeout: 3_000 }).toBeLessThanOrEqual(width);
    await expect.poll(() => cutOff(page), { message: `content cut off at the edge at ${width}px`, timeout: 3_000 }).toEqual([]);
  }
}

/** Visible content that runs past the screen edge. The page itself clips sideways overflow, so this would show
    as a cut-off card rather than a scroll bar. Content inside its own scroller or clipping box is fine. */
export function cutOff(page: Page) {
  return page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    // A scroller is meant to hold wide content; a clipping box counts only if it is narrower than the screen
    // (the page wrappers clip at full width, which is exactly what hides a cut-off card).
    const holds = (up: Element) => {
      const x = getComputedStyle(up).overflowX, box = up.getBoundingClientRect();
      return x === "auto" || x === "scroll" || (["hidden", "clip"].includes(x) && box.width < vw - 2);
    };
    return [...document.querySelectorAll("body *")].filter((el) => {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0 || (r.right <= vw + 1 && r.left >= -1)) return false;
      if (el.closest("[aria-hidden=true], .sr-only") || getComputedStyle(el).position === "fixed") return false;
      for (let up = el.parentElement; up && up !== document.body; up = up.parentElement) if (holds(up)) return false;
      return true;
    }).slice(0, 5).map((el) => `${el.tagName.toLowerCase()}.${String(el.getAttribute("class") ?? "").slice(0, 60)}`);
  });
}

/** Content that runs out of a clipping box inside `scope` (a card with overflow hidden), so part of it is silently
    cut and the rest can sit over its neighbours. cutOff() misses this: it only looks at the screen edge.
    Text that a box shortens on purpose ("…" with truncate) stays inside its own box and is fine; so is content
    inside a scroller and screen-reader-only text. Returns up to 5 "how far · what · inside what" lines. */
export function clipped(page: Page, scope: string) {
  return page.locator(scope).evaluateAll((roots) => {
    const name = (el: Element) => `${el.tagName.toLowerCase()}${el.id ? "#" + el.id : ""} "${(el.textContent ?? "").trim().slice(0, 30)}"`;
    const out: string[] = [];
    for (const root of roots) for (const el of [root, ...root.querySelectorAll("*")]) {
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1 || el.closest(".sr-only, [aria-hidden=true]")) continue;
      for (let up = el.parentElement; up && up !== document.body; up = up.parentElement) {
        const x = getComputedStyle(up).overflowX;
        if (x === "auto" || x === "scroll") break;
        if (x === "hidden" || x === "clip") {
          const box = up.getBoundingClientRect(), over = Math.max(r.right - box.right, box.left - r.left);
          if (over > 1) out.push(`${Math.round(over)}px · ${name(el)} · inside ${name(up)}`);
          break;
        }
      }
    }
    return out.slice(0, 5);
  });
}

/** Keep the camera tracks reachable from the test, to check they are turned off. */
export async function keepTracks(page: Page) {
  await page.addInitScript(() => {
    const media = navigator.mediaDevices;
    const get = media.getUserMedia.bind(media);
    media.getUserMedia = async (constraints) => {
      const stream = await get(constraints);
      Object.assign(window, { testTracks: stream.getTracks(), testStream: stream });
      return stream;
    };
  });
}

export const trackStates = (page: Page) => page.evaluate(() =>
  (window as unknown as { testTracks: MediaStreamTrack[] }).testTracks.map((track) => track.readyState));

export const recordingClock = (page: Page) => page.getByLabel(/^เวลาที่อัด /);

export async function startRecording(page: Page) {
  await page.getByRole("button", { name: "เปิดกล้อง", exact: true }).click();
  await page.getByRole("button", { name: "ติ๊กครบทุกข้อ (ยืนยันพร้อมอัด)" }).click();
  await page.getByLabel("นับถอยหลัง").selectOption("0");
  await page.getByRole("button", { name: "เริ่มอัด", exact: true }).click();
  await expect(recordingClock(page)).toHaveText(/0:0[1-9]/);
}

export const mainNav = (page: Page) => page.getByRole("navigation", { name: "เมนูหลัก" }).first();
