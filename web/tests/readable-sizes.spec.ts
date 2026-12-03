import type { Page } from "@playwright/test";
import { test, expect, finishedRound, newRound, openCard, openResult, seenReveal } from "./helpers";

// Text a user cannot read and targets a finger cannot hit (scrutiny, 4 Dec 2026): 10 px labels on the home page,
// radar names drawn at 8 px on a phone (the chart scaled its 13-unit labels down with it) and 5 px evidence marks.
// Text stays at 11 px or more; a tap target is at least 24 x 24 px (WCAG 2.2, 2.5.8).

/** Visible text under 11 px (an SVG label counts at its drawn size, after the chart is scaled) and tap targets under
 *  24 x 24 px. Allowed small targets: a link inside a sentence (it keeps the line height of the text around it), a
 *  checkbox whose label is the 24 px target, and the density strip (its bars tile the strip, tested below). An
 *  invisible ::before margin around a target counts as part of it. */
const sizeProblems = (page: Page) => page.evaluate(() => {
  const shown = (el: Element) => {
    const s = getComputedStyle(el), b = el.getBoundingClientRect();
    return b.width > 0 && b.height > 0 && s.visibility !== "hidden" && s.opacity !== "0" && !el.closest("[aria-hidden=true], [inert], .sr-only");
  };
  const out: string[] = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const el = n.parentElement;
    if (!el || !n.textContent?.trim() || !shown(el)) continue;
    const px = parseFloat(getComputedStyle(el).fontSize) * (el instanceof SVGElement ? el.getScreenCTM()?.a ?? 1 : 1);
    if (px < 10.95) out.push(`text ${px.toFixed(1)}px "${n.textContent.trim().slice(0, 30)}"`);
  }
  for (const el of document.querySelectorAll<HTMLElement>("a[href], button, input:not([type=hidden]), select, textarea, [role=button], [role=tab], [tabindex='0']")) {
    if (!shown(el) || el.closest("[data-density]")) continue;
    const b = el.getBoundingClientRect(), before = getComputedStyle(el, "::before");
    const grow = (v: string) => (before.position === "absolute" && before.content !== "none" ? Math.max(0, -parseFloat(v) || 0) : 0);
    const w = b.width + grow(before.left) + grow(before.right), h = b.height + grow(before.top) + grow(before.bottom);
    if (w >= 23.5 && h >= 23.5) continue;
    const label = el.closest("label")?.getBoundingClientRect();
    if (label && label.width >= 23.5 && label.height >= 23.5) continue;
    const inSentence = getComputedStyle(el).display === "inline" && [...(el.parentElement?.childNodes ?? [])].some((t) => t.nodeType === 3 && t.textContent?.trim());
    if (inSentence) continue;
    out.push(`target ${Math.round(w)}x${Math.round(h)} <${el.tagName.toLowerCase()}> "${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim().slice(0, 30)}"`);
  }
  return [...new Set(out)];
});

test("text is at least 11 px and every tap target at least 24 px on the main pages, phone and desktop", async ({ page, request }) => {
  test.setTimeout(150_000);
  const a = await finishedRound(request), b = await finishedRound(request), fresh = await newRound(request);
  await seenReveal(page, a, b);
  const result = `/sessions/${b}`;
  const paths = ["/", "/new", "/progress", result, `/compare?a=${a}&b=${b}`, `/sessions/${fresh}/video`, "/settings"];
  for (const width of [360, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    for (const path of paths) {
      await page.goto(path);
      await expect(page.locator("main").first()).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      if (path === result) {
        await expect(page.locator("[data-criterion]")).toHaveCount(8);
        // the evidence strips become buttons once the video can play, and every card's charts count too
        await expect(page.locator("[data-density]")).toHaveAttribute("role", "toolbar");
        for (const code of await page.locator("[data-criterion]").evaluateAll((els) => els.map((el) => el.getAttribute("data-criterion")!))) await openCard(page, code);
      }
      await expect.poll(() => sizeProblems(page), { message: `${path} at ${width}px` }).toEqual([]);
    }
  }
});

test("radar names stay 12 px or more, inside the chart and apart, from a small phone to desktop", async ({ page, request }) => {
  const id = await finishedRound(request);
  await openResult(page, id);
  const radar = page.getByRole("img", { name: /^กราฟเรดาร์ 8 เกณฑ์/ }).first();
  for (const width of [320, 360, 768, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    await page.evaluate(() => document.fonts.ready);
    await expect.poll(() => radar.evaluate((svg: SVGSVGElement) => {
      const box = svg.getBoundingClientRect(), out: string[] = [];
      const labels = [...svg.querySelectorAll<SVGTextElement>("text[data-label]")].map((t) => ({ t, r: t.getBoundingClientRect() }));
      if (labels.length !== 8) out.push(`${labels.length} labels`);
      labels.forEach(({ t, r }, i) => {
        const px = parseFloat(getComputedStyle(t).fontSize) * (t.getScreenCTM()?.a ?? 1);
        if (px < 11.95) out.push(`${t.dataset.label} ${px.toFixed(1)}px`);
        if (r.left < box.left - 1 || r.right > box.right + 1 || r.top < box.top - 1 || r.bottom > box.bottom + 1) out.push(`${t.dataset.label} outside the chart`);
        labels.slice(i + 1).forEach(({ t: u, r: q }) => {
          if (r.left < q.right && q.left < r.right && r.top < q.bottom && q.top < r.bottom) out.push(`${t.dataset.label} over ${u.dataset.label}`);
        });
      });
      return out;
    }), { message: `radar at ${width}px` }).toEqual([]);
  }
});

test("the whole density strip can be tapped: its bars fill it and a tap jumps to the time under the finger", async ({ page, request }) => {
  const id = await finishedRound(request);
  await page.setViewportSize({ width: 360, height: 800 });
  await openResult(page, id);
  const strip = page.getByRole("toolbar", { name: /^ความหนาแน่นของช่วงหยุดและเสียงเติม/ });
  await expect(strip).toBeVisible();
  const video = page.getByLabel("วิดีโอการซ้อม", { exact: true });
  await expect.poll(() => video.evaluate((el: HTMLVideoElement) => el.readyState)).toBeGreaterThanOrEqual(1);
  // a seek also starts playback, so keep the time each seek asked for
  await video.evaluate((el: HTMLVideoElement) => {
    const seeks: number[] = [];
    Object.assign(window, { seeks });
    el.addEventListener("seeking", () => seeks.push(el.currentTime));
  });
  const lastSeek = () => page.evaluate(() => (window as unknown as { seeks: number[] }).seeks.at(-1) ?? -1);
  await strip.scrollIntoViewIfNeeded();
  const layout = () => strip.evaluate((el) => {
    const s = el.getBoundingClientRect(), bars = [...el.querySelectorAll("button")].map((b) => b.getBoundingClientRect()), gaps: string[] = [];
    if (Math.abs(bars[0].left - s.left) > 0.5 || Math.abs(bars[bars.length - 1].right - s.right) > 0.5) gaps.push("the bars do not reach both ends");
    bars.forEach((b, i) => {
      if (Math.abs(b.top - s.top) > 0.5 || Math.abs(b.height - s.height) > 0.5) gaps.push(`bar ${i} is not full height`);
      if (i > 0 && b.left - bars[i - 1].right > 0.5) gaps.push(`gap before bar ${i}`);
    });
    return { x: s.left, y: s.top, w: s.width, h: s.height, gaps };
  });
  expect((await layout()).gaps).toEqual([]);
  // the fixture clip is 5 s long: 30% and 70% across the strip are 1.5 s and 3.5 s
  for (const at of [0.3, 0.7]) {
    const box = await layout();
    await page.mouse.click(box.x + box.w * at, box.y + box.h / 2);
    await expect.poll(lastSeek).toBeCloseTo(5 * at, 1);
  }
});
