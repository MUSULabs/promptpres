import { test, expect, type Page } from "./helpers";
import { GUEST, PASSWORD, finishedRound, frames, lineCount, noSideScroll, openResult, recordingClock, seenReveal, startRecording } from "./helpers";
const LOGIN_ORIGIN = `http://127.0.0.1:${(Number(process.env.PROMPTPRES_TEST_PORT) || 18370) + 1}`;

// Runs against the second test API (port 18371) started with PROMPTPRES_REQUIRE_LOGIN=1.

async function register(page: Page, name: string, email: string) {
  await page.getByLabel("ชื่อที่แสดง", { exact: true }).fill(name);
  await page.getByLabel("อีเมล", { exact: true }).fill(email);
  await page.getByLabel("รหัสผ่าน", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "สมัครและเริ่มซ้อม", exact: true }).click();
  await expect(page.locator("[data-account-menu]")).toContainText(name);
}

async function login(page: Page, email: string) {
  await page.getByLabel("อีเมล", { exact: true }).fill(email);
  await page.getByLabel("รหัสผ่าน", { exact: true }).fill(PASSWORD);
  await page.locator("[data-auth-card] form").getByRole("button", { name: "เข้าสู่ระบบ", exact: true }).click();
}

const account = (page: Page) => page.locator("[data-account-menu]");

async function signOut(page: Page) {
  await account(page).getByRole("button").first().click();
  await page.getByRole("menuitem", { name: "ออกจากระบบ" }).click();
}

test("the landing is public but rehearsal routes and API still require an account", async ({ page, request }) => {
  expect((await request.get("/api/sessions")).status()).toBe(401);
  expect((await request.post("/api/sessions", { data: { target_duration_s: 900 } })).status()).toBe(401);
  const historyRequests: string[] = [];
  page.on("request", (entry) => {
    if (new URL(entry.url()).pathname === "/api/sessions") historyRequests.push(entry.url());
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("navigation", { name: "เมนูหลัก" })).toHaveCount(0);
  await expect(page.getByText("ข้อมูลตัวอย่าง").first()).toBeVisible();       // the sample result says what it is
  expect(historyRequests).toHaveLength(0);
  for (const path of ["/new", "/sessions/s_missing", "/sessions/s_missing/video", "/progress", "/settings"]) {
    await page.goto(path);
    await expect(page).toHaveURL((url) => url.pathname === "/login" && url.searchParams.get("next") === path);
    await expect(page.getByRole("button", { name: GUEST })).toBeVisible();
  }
});

test("the landing and login pages fit every width and have their own tab titles", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page).toHaveTitle("PromptPre's");
  await noSideScroll(page, [320, 390, 768, 1440]);
  await page.goto("/login");
  await expect(page.getByRole("button", { name: GUEST })).toBeVisible();
  await expect(page).toHaveTitle("เข้าสู่ระบบ · PromptPre's");
  await noSideScroll(page, [320, 390, 768, 1440]);
});

test.describe("with motion", () => {
  test.use({ reducedMotion: "no-preference" });

  test("the curtain can be skipped and the start button reaches the sign-in card", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");
    const skip = page.getByRole("button", { name: "ข้าม", exact: true });   // the curtain (the headline has its own)
    await expect(skip).toBeVisible();
    await skip.click();
    await expect(skip).toHaveCount(0);
    await page.locator("#main-content").getByRole("link", { name: /เริ่มใช้งานฟรี/ }).click();
    await expect(page).toHaveURL(/#start$/);
    await expect(page.locator("#start [data-auth-card]")).toBeInViewport();
  });

  test("the headline can be skipped, the scroll walks the laptop to the result, and the pin can be skipped", async ({ page }) => {
    test.setTimeout(60_000);
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");
    await page.getByRole("button", { name: "ข้าม", exact: true }).click();          // the curtain
    const headline = page.locator("[data-headline]");
    await expect(headline).toHaveAttribute("data-headline", "playing");
    await page.getByRole("button", { name: "ข้ามแอนิเมชันหัวข้อ" }).click();
    await expect(headline).toHaveAttribute("data-headline", "done");
    await expect(page.getByRole("button", { name: "ฟังอีกครั้ง" })).toBeVisible();
    // the typed words are never clipped at the line box: Thai marks above and below (ขึ้น, ให้) stay whole
    for (const clip of await page.locator(".sh-word").evaluateAll((els) => els.map((el) => getComputedStyle(el).clipPath)))
      expect(clip === "none" || clip.includes("-"), clip).toBe(true);
    const device = page.locator("[data-hero-step]");
    await expect(device).toHaveAttribute("data-hero-step", "record");
    await page.mouse.move(640, 400);
    await expect(async () => {
      await page.mouse.wheel(0, 400);
      await expect(device).toHaveAttribute("data-hero-step", "result", { timeout: 1_000 });
    }).toPass({ timeout: 20_000 });
    await page.getByRole("button", { name: "ข้ามช่วงนี้" }).click();
    await expect(page.locator("#hero h1")).not.toBeInViewport({ timeout: 10_000 });
  });
});

test("reduced motion shows the landing without the curtain, and P'Pre (not a 3D scene) stands by the sign-up card", async ({ page }) => {
  const loaded: string[] = [];
  page.on("request", (r) => loaded.push(new URL(r.url()).pathname));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await expect(page.locator("[data-skip]")).toHaveCount(0);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.locator("#start").scrollIntoViewIfNeeded();
  await expect(page.locator("#start [data-auth-card]")).toBeVisible();
  await expect(page.locator("#start").getByRole("img", { name: /พี่พรีต์/ })).toBeVisible();
  expect(loaded.filter((p) => /Stage3D|three/i.test(p))).toEqual([]);
});

test("landing headings keep their lines, and the page has a description for search and link previews", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator('meta[name="description"]')).toHaveAttribute("content", /8 เกณฑ์/);
  await expect(page.locator('meta[property="og:title"]')).toHaveAttribute("content", /PromptPre's/);
  for (const width of [390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await frames(page);
    expect(await lineCount(page.locator("#start h2")), `closing heading at ${width}px`).toBe(2);
  }
  await page.goto("/login");
  for (const width of [768, 1024]) {
    await page.setViewportSize({ width, height: 900 });
    await frames(page);
    expect(await lineCount(page.getByRole("heading", { level: 1 })), `login heading at ${width}px`).toBeLessThanOrEqual(2);
  }
});

test("the cookie notice waits until the visitor has scrolled past the hero", async ({ page }) => {
  await page.addInitScript(() => localStorage.removeItem("pp-v2-cookie-seen"));      // runs after the helper's script
  await page.setViewportSize({ width: 375, height: 667 });
  await page.goto("/");
  const notice = page.getByRole("region", { name: "การใช้คุกกี้" });
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(notice).toHaveCount(0);
  await page.mouse.wheel(0, 900);
  await expect(notice).toBeVisible();
  await notice.getByRole("button", { name: "เข้าใจแล้ว" }).click();
  await expect(notice).toHaveCount(0);
});

test("hero lights sit below the header and can be switched; the header comes back on keyboard focus", async ({ page }) => {
  for (const [width, height] of [[390, 844], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await page.getByRole("button", { name: "ไฟดวงที่ 3 ติด" }).click();          // the header used to catch this click
    await expect(page.getByRole("button", { name: /^ไฟดวงที่ 4/ })).toHaveAttribute("aria-pressed", "false");
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.mouse.move(640, 400);
  const cta = page.locator("header").getByRole("link", { name: "เริ่มใช้งานฟรี" });
  // scrolling down hides the header (retried: under load the first wheel can come before the page can scroll)
  await expect(async () => {
    await page.mouse.wheel(0, 800);
    await expect(cta).not.toBeInViewport({ timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
  await cta.focus();
  await expect(cta).toBeInViewport();
});

test("the 8-criteria cards fit a short laptop screen", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 560 });
  await page.goto("/");
  const section = page.locator('section[aria-label="1 รอบซ้อม ได้ผล 8 เกณฑ์"]');
  await section.scrollIntoViewIfNeeded();
  await expect.poll(async () => {
    const box = await section.boundingBox(), last = await section.locator(".split-card").last().boundingBox();
    return !!box && !!last && last.y + last.height <= box.y + box.height + 1;
  }).toBe(true);
});

test("on a phone the header has a login link, 'start free' lands on the sign-up card, and the sample radar works without a mouse", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  await page.goto("/");
  await expect(page.getByRole("banner").getByRole("link", { name: "เข้าสู่ระบบ" })).toBeInViewport();
  await expect(page.locator("#story").getByRole("img", { name: /^ภาพตัวอย่างหน้าจอ ขั้นที่ 1/ })).toBeVisible();
  const chip = page.locator("#try").getByRole("button", { name: "หยุดยาว" });
  await chip.press("Enter");
  await expect(page.locator("#try h3")).toHaveText("การหยุดพูดยาว");
  await expect(chip).toHaveAttribute("aria-pressed", "true");
  await page.locator("#main-content").getByRole("link", { name: /เริ่มใช้งานฟรี/ }).press("Enter");
  await expect(page.locator("#start").getByRole("button", { name: GUEST })).toBeInViewport();
});

test("the hero headline shows what is caught, and the laptop's step buttons switch the sample screen", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  // screen readers get the plain headline; reduced motion shows the end state with both notes
  await expect(page.getByRole("heading", { level: 1, name: "ซ้อมพรีเซนต์ให้พร้อมก่อนขึ้นเวที" })).toBeVisible();
  await expect(page.locator("[data-headline]")).toHaveAttribute("data-headline", "done");
  await expect(page.locator(".sh-tag-filler")).toContainText("เสียงเติม");
  await expect(page.locator(".sh-tag-pause")).toContainText("หยุดยาว");
  const device = page.locator("[data-hero-step]");
  await expect(device).toHaveAttribute("data-hero-step", "result");
  const steps = page.getByRole("group", { name: "ขั้นตอนในภาพตัวอย่าง" });
  await steps.getByRole("button", { name: "อัด" }).click();
  await expect(device).toHaveAttribute("data-hero-step", "record");
  await expect(page.getByRole("img", { name: /^ภาพตัวอย่างหน้าจอ.*กำลังอัดคลิปซ้อม/ })).toBeVisible();
  await expect(steps.getByRole("button", { name: "อัด" })).toHaveAttribute("aria-pressed", "true");
});

test("P'Pre walks the page on large screens, steps aside at the hero, and can be closed for good", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const companion = page.locator("[data-companion]");
  await expect(companion).toHaveCount(0);                       // the hero has its own P'Pre
  await page.goto("/#try");
  await expect(companion).toBeVisible();
  await expect(companion.getByRole("button", { name: /^พี่พรีต์: ลองกดชื่อเกณฑ์/ })).toBeVisible();
  await companion.getByRole("button", { name: "ซ่อนพี่พรีต์" }).click();
  await expect(companion).toHaveCount(0);
  await page.reload();
  await expect(page.locator("#try")).toBeVisible();
  await expect(companion).toHaveCount(0);
});

test("an unknown address is a backstage door with a way home", async ({ page }) => {
  await page.goto("/no-such-page");
  await expect(page.getByRole("heading", { level: 1, name: "ไม่พบหน้านี้" })).toBeVisible();
  await expect(page.getByText("BACKSTAGE")).toBeVisible();
  await expect(page.getByText(/ประตูนี้พาไปหลังเวที/)).toBeVisible();
});

test("every link and button on the landing takes a real click, footer links included", async ({ page }) => {
  test.setTimeout(90_000);
  for (const width of [1280, 375]) {
    await page.setViewportSize({ width, height: width > 400 ? 800 : 740 });
    await page.goto("/");
    await page.evaluate(() => localStorage.setItem("pp-v2-cookie-seen", "1"));
    await page.reload();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const all = page.locator("main a, main button, footer a").filter({ visible: true });
    const n = await all.count();
    expect(n).toBeGreaterThan(20);
    const blocked: string[] = [];
    for (let i = 0; i < n; i++) {
      const el = all.nth(i);
      // trial: Playwright scrolls it into view and checks that the click would land on it, then does not click
      await el.click({ trial: true, timeout: 3_000 }).catch(async () => blocked.push(`${width}px: ${(await el.innerText().catch(() => "")) || await el.getAttribute("aria-label")}`));
    }
    expect(blocked).toEqual([]);
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.locator("footer").getByRole("link", { name: "เกี่ยวกับ" }).click();
  await expect(page).toHaveURL(/\/about$/);
});

test("stage lights start fully lit, the skills lead with speech and body, and the hero names what it catches", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/");
  await expect(page.locator("#stage-lights").getByRole("button", { pressed: true })).toHaveCount(5);
  await expect(page.locator("[data-skill-lead]")).toHaveCount(2);
  await expect(page.locator('[data-skill-lead="speech"]')).toContainText("จุดเด่น");
  await expect(page.locator('[data-skill-lead="body"]')).toContainText("ไม่ใช่การสบตา");   // says what N2 measures today
  const catches = page.getByRole("list", { name: "ตัวอย่างสิ่งที่ระบบจับได้" });
  await expect(catches).toContainText("เสียงเติม");
  await expect(catches).toContainText("หันหน้าหาผู้ฟัง");
  await expect(page.locator("#hero dl")).toHaveCount(0);                                   // no 8 / 4 / 0 numbers
  await expect(page.locator("#hero")).not.toContainText("ลองกดดวงไฟด้านบน");               // owner, 30 Nov 2026: both lines removed
  await expect(page.locator("#hero")).not.toContainText("สำหรับนักศึกษามหาวิทยาลัย");
  expect((await page.locator("body").innerText()).match(/[\p{Emoji_Presentation}→⚠↑↓▶]/u)?.[0] ?? null).toBeNull(); // icons, not symbols
});

test("switching login and register grows the card in place instead of jumping", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/#start");
  const card = page.locator("#start [data-auth-card]");
  await expect(card).toBeInViewport();
  // the card's place inside its section (the page itself may still be scrolling to #start)
  const offset = async () => { const [c, s] = [await card.boundingBox(), await page.locator("#start").boundingBox()]; return c!.y - s!.y; };
  // wait for the card's slide-in to finish: two readings 300 ms apart must agree
  let top = NaN;
  await expect.poll(async () => { const a = await offset(); await page.waitForTimeout(300); top = await offset(); return Math.abs(a - top); }, { timeout: 10_000 }).toBeLessThan(0.5);
  const mode = page.getByRole("group", { name: "เลือกเข้าสู่ระบบหรือสมัครสมาชิก" });
  await mode.getByRole("button", { name: "สมัครสมาชิก" }).click();
  await expect(page.getByLabel("ชื่อที่แสดง")).toBeVisible();
  expect(Math.abs(await offset() - top)).toBeLessThan(2);
  await mode.getByRole("button", { name: "เข้าสู่ระบบ" }).click();
  await expect(page.getByLabel("ชื่อที่แสดง")).toHaveCount(0);
  expect(Math.abs(await offset() - top)).toBeLessThan(2);
});

test("a signed-in user reaches the landing from the sidebar, and it points back into the app", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  expect((await page.request.post("/api/auth/guest")).ok()).toBe(true);
  await page.goto("/");
  await page.getByRole("link", { name: "หน้าแรกเว็บไซต์" }).first().click({ timeout: 20_000 });
  await expect(page).toHaveURL(/\/welcome$/);
  await expect(page.locator("header").getByRole("link", { name: "ไปหน้าหลัก" })).toBeVisible();
  await expect(page.locator("#hero").getByRole("link", { name: "เริ่มซ้อมรอบใหม่" })).toBeVisible();
  await expect(page.locator("#start [data-auth-card]")).toHaveCount(0);
  const card = page.locator("#start [data-signed-in-card]");
  await expect(card).toContainText("Guest");
  await card.getByRole("link", { name: "ไปหน้าหลัก" }).click();
  await expect(page).toHaveURL(/\/$/);
});

test("Guest button on the landing opens practice setup and a rehearsal can be analysed", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const start = page.locator("#main-content").getByRole("link", { name: /เริ่มใช้งานฟรี/ });
  expect((await start.boundingBox())?.height).toBeGreaterThanOrEqual(44);
  await start.press("Enter");
  await expect(page).toHaveURL(/#start$/);
  await page.locator("#start").getByRole("button", { name: GUEST }).click();
  await expect(page).toHaveURL("/new");
  await expect(page.getByRole("button", { name: "ไปตั้งหัวข้อ" })).toBeVisible();
  const id = await finishedRound(page.request);
  await page.goto("/");
  await expect(page.locator(`#history [data-session="${id}"] a`)).toHaveAttribute("href", `/sessions/${id}`);
  await openResult(page, id);
});

test("dashboard shows an empty state, then a real unfinished round with a resume link", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/login");
  await page.getByRole("button", { name: GUEST }).click();
  await expect(page.getByRole("heading", { name: "ยังไม่มีรอบซ้อม" })).toBeVisible();
  await expect(page.getByRole("link", { name: "ซ้อมรอบแรก" })).toBeVisible();
  await expect(page.getByRole("region", { name: "แนวโน้มผลการฝึกซ้อมข้ามรอบ" })).toHaveCount(0);
  const response = await page.request.post("/api/sessions", { data: { target_duration_s: 900 } });
  expect(response.status()).toBe(201);
  const { session_id: id } = await response.json();
  await page.reload();
  const active = page.getByRole("region", { name: "กำลังดำเนินการ" });
  await expect(active).toContainText("ยังไม่ได้ส่งวิดีโอ");
  await active.getByRole("link", { name: "ทำต่อ" }).press("Enter");
  await expect(page).toHaveURL(`/sessions/${id}/video`);
});

test("a round that was set up but not sent can be continued from /new without making another", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: GUEST }).click();
  await expect(page.getByRole("heading", { name: "ยังไม่มีรอบซ้อม" })).toBeVisible();
  const response = await page.request.post("/api/sessions", { data: { target_duration_s: 600 } });
  expect(response.status()).toBe(201);
  const { session_id: id } = await response.json();
  await page.goto("/new");
  let created = 0;
  page.on("request", (r) => { if (r.method() === "POST" && new URL(r.url()).pathname === "/api/sessions") created += 1; });
  await page.locator("[data-unsent]").getByRole("button", { name: "ทำรอบนั้นต่อ" }).click();
  await expect(page.getByRole("heading", { name: "หัวข้อที่จะนำเสนอ" })).toBeFocused();
  await expect(page.getByLabel("เวลาเป้าหมายในการนำเสนอ (นาที)")).toHaveValue("10");
  await page.getByRole("button", { name: "ข้ามหัวข้อ" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "ข้ามและไปขั้นวิดีโอ" }).click();
  await expect(page).toHaveURL(`/sessions/${id}/video`);
  expect(created).toBe(0);
});

test("a visitor can record, submit, review and start another rehearsal at narrow widths", async ({ page }) => {
  const widths = [320, 360, 390, 430, 768, 1024, 1280, 1440];
  async function reflows() {
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth), `viewport ${width}px`).toBeLessThanOrEqual(width);
    }
    await page.setViewportSize({ width: 390, height: 844 });
  }

  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await reflows();
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "ข้ามไปเนื้อหาหลัก" });
  await expect(skip).toBeFocused();
  expect(await skip.evaluate((link) => getComputedStyle(link).outlineStyle)).not.toBe("none");
  await skip.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();

  await page.goto("/login");
  await reflows();
  await page.getByRole("button", { name: GUEST }).press("Enter");
  await expect(page.getByRole("heading", { name: "ยังไม่มีรอบซ้อม" })).toBeVisible();
  await reflows();
  const start = page.getByRole("link", { name: "ซ้อมรอบแรก" });
  expect((await start.boundingBox())?.height).toBeGreaterThanOrEqual(44);
  await start.press("Enter");
  await expect(page.getByRole("button", { name: "ไปตั้งหัวข้อ" })).toBeVisible();
  await reflows();
  await page.getByRole("button", { name: "ไปตั้งหัวข้อ" }).press("Enter");
  await page.getByRole("button", { name: "ข้ามหัวข้อ" }).press("Enter");
  await page.getByRole("button", { name: "ข้ามและไปขั้นวิดีโอ" }).press("Enter");
  await expect(page.getByRole("group", { name: "โหมดวิดีโอ" })).toBeVisible();
  await reflows();
  const [, id] = page.url().match(/\/sessions\/([^/]+)\/video$/) ?? [];
  await seenReveal(page, id);
  await page.getByRole("button", { name: "เปิดกล้อง", exact: true }).click();
  await page.getByLabel("นับถอยหลัง").selectOption("0");
  await page.getByRole("button", { name: /ติ๊กครบทุกข้อ/ }).click();
  await page.getByRole("button", { name: "เริ่มอัด", exact: true }).click();
  const stop = page.getByRole("button", { name: "หยุดอัด" });
  await expect(recordingClock(page)).toHaveText(/0:0[1-9]/);
  expect((await stop.boundingBox())?.height).toBeGreaterThanOrEqual(44);
  await stop.click();
  await expect(page.getByLabel("คลิปที่อัดไว้")).toBeVisible();
  await page.getByRole("button", { name: "ส่งวิเคราะห์", exact: true }).click();
  await expect(page.getByText("รอบของคุณอยู่ในคิวแล้ว")).toBeVisible();
  expect((await page.request.post(`/browser-test/${id}/processing`)).ok()).toBeTruthy();
  await expect(page.getByText("ระบบกำลังดูคลิปของคุณ")).toBeVisible();
  expect((await page.request.post(`/browser-test/${id}/partial`)).ok()).toBeTruthy();
  await expect(page.locator("[data-criterion]")).toHaveCount(8);
  await reflows();
  await page.getByRole("link", { name: "เริ่มซ้อมอีกครั้ง" }).press("Enter");
  await expect(page).toHaveURL("/new");
  await expect(page.getByRole("main")).toBeFocused();
});

test("registering from Guest moves the rehearsal to the new account and other accounts cannot open it", async ({ page, browser }) => {
  await page.goto("/");
  await page.getByRole("banner").getByRole("link", { name: "เข้าสู่ระบบ" }).click();
  await expect(page).toHaveURL("/login");
  await page.getByRole("button", { name: GUEST }).click();
  await expect(account(page)).toContainText("Guest (ทดลองใช้)");
  const id = await finishedRound(page.request);
  const email = `owner-${id}@example.com`;
  const guestAccount = account(page).getByRole("button").first();
  await guestAccount.press("Enter");
  const registerLink = page.getByRole("menuitem", { name: "สมัครสมาชิกเพื่อเก็บประวัติ" });
  await expect(registerLink).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(registerLink).toBeHidden();
  await expect(guestAccount).toBeFocused();
  await guestAccount.press("Enter");
  await registerLink.click();
  // D-066: only registering moves Guest rounds, so the login tab says so before a Guest signs in elsewhere.
  await page.getByRole("group", { name: "เลือกเข้าสู่ระบบหรือสมัครสมาชิก" }).getByRole("button", { name: "เข้าสู่ระบบ" }).click();
  await expect(page.getByRole("note")).toContainText("จะไม่ย้ายตามไป");
  await page.getByRole("group", { name: "เลือกเข้าสู่ระบบหรือสมัครสมาชิก" }).getByRole("button", { name: "สมัครสมาชิก" }).click();
  await expect(page.getByRole("note")).toHaveCount(0);
  await register(page, "เจ้าของรอบซ้อม", email);
  await openResult(page, id);

  // The same member in a fresh browser: the rehearsal belongs to the account, not to the old Guest cookie.
  const second = await browser.newContext({ reducedMotion: "reduce" });
  const again = await second.newPage();
  await again.addInitScript(() => localStorage.setItem("pp-v2-tour-done", "1"));
  await seenReveal(again, id);
  await again.goto(`${LOGIN_ORIGIN}/sessions/${id}`);
  await expect(again).toHaveURL((url) => url.pathname === "/login" && url.searchParams.get("next") === `/sessions/${id}`);
  await login(again, email);
  await expect(again).toHaveURL(`${LOGIN_ORIGIN}/sessions/${id}`);
  await expect(again.locator("[data-criterion]")).toHaveCount(8);
  await expect(account(again)).toContainText("เจ้าของรอบซ้อม");
  await signOut(again);
  await expect(again).toHaveURL((url) => url.pathname === "/login");
  expect((await again.request.get(`${LOGIN_ORIGIN}/api/sessions/${id}`)).status()).toBe(401);
  await second.close();

  // A different Guest has an empty history and gets 404 for that rehearsal.
  const third = await browser.newContext();
  const stranger = await third.newPage();
  await stranger.goto(`${LOGIN_ORIGIN}/login`);
  await stranger.getByRole("button", { name: GUEST }).click();
  await expect(account(stranger)).toContainText("Guest (ทดลองใช้)");
  expect((await stranger.request.get(`${LOGIN_ORIGIN}/api/sessions/${id}`)).status()).toBe(404);
  expect(await (await stranger.request.get(`${LOGIN_ORIGIN}/api/sessions`)).json()).toEqual([]);
  await third.close();
});

test("logging out with an unsent clip asks first, and staying keeps the clip and the account", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: GUEST }).click();
  await expect(account(page)).toContainText("Guest (ทดลองใช้)");
  const response = await page.request.post("/api/sessions", { data: { target_duration_s: 900 } });
  expect(response.status()).toBe(201);
  const { session_id: id } = await response.json();
  await page.goto(`/sessions/${id}/video`);
  await startRecording(page);
  await page.getByRole("button", { name: "หยุดอัด" }).click();
  await expect(page.getByLabel("คลิปที่อัดไว้")).toBeVisible();

  await signOut(page);
  const dialog = page.getByRole("dialog", { name: "ออกจากขั้นวิดีโอหรือไม่?" });
  await expect(dialog).toContainText("ยังไม่ได้ส่งวิเคราะห์");
  await dialog.getByRole("button", { name: "ยกเลิก", exact: true }).click();
  await expect(dialog).toBeHidden();
  await page.evaluate(() => new Promise((resolve) => setTimeout(resolve, 0)));
  await expect(page).toHaveURL(`/sessions/${id}/video`);
  await expect(page.getByLabel("คลิปที่อัดไว้")).toBeVisible();
  expect((await page.request.get(`/api/sessions/${id}`)).status()).toBe(200);   // still signed in

  await signOut(page);
  await dialog.getByRole("button", { name: "ออกและทิ้งคลิป" }).click();
  await expect(page).toHaveURL((url) => url.pathname === "/login");
  await expect(page.getByRole("button", { name: GUEST })).toBeVisible();
  expect((await page.request.get(`/api/sessions/${id}`)).status()).toBe(401);
});
