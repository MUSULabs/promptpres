"use strict";

// Usage from the code repo: node research/collector/print_readings.cjs <output.pdf> [--archive]
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("../../web/node_modules/playwright");

async function print(output, archive) {
  const browser = await chromium.launch({ channel: process.env.PROMPTPRES_TEST_BROWSER_CHANNEL || "chrome" });
  try {
    const context = await browser.newContext({ offline: true });
    const page = await context.newPage();
    await page.goto(pathToFileURL(path.join(__dirname, "index.html")).href);
    const book = await page.evaluate(archive => {
      const escape = value => value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
      const passage = (step, extra = "") => `<div class="line"><b>${escape(cueTitle(step))}${extra}</b><p>${
        escape(step.reading_th).replace(/(\[[^\]]+\])/g, '<em>$1</em>')}</p></div>`;
      const header = (id, title, part) => `<header><small>เรื่อง ${id} · ${part}</small><h1>${escape(title)}</h1></header>`;
      const firstGroup = archive ? 6 : 0;
      const groups = archive ? TOPIC_GROUPS.slice(firstGroup) : TOPIC_GROUPS.slice(0, 6);
      const selected = TOPICS.slice(firstGroup * 5, (firstGroup + groups.length) * 5);
      const title = archive ? "บทอ่านจากโครงงานรุ่นพี่ 15 เรื่อง" : "บทอ่านสำหรับอัด 30 เรื่อง";
      const pages = groups.map((group, i) => {
        const links = selected.slice(i * 5, (i + 1) * 5).map(([id, title]) => `<li><a href="#topic-${id}">${id} · ${escape(title)}</a></li>`).join("");
        return `<div><h2>${group}</h2><ol>${links}</ol></div>`;
      });
      const cover = `<section class="sheet cover"><header><small>PromptPre’s · D-071</small><h1>${title}</h1></header>
        <p>เลือกหนึ่งเรื่อง ใช้ตลอด 7 เทก เปิดที่บทอ่านปกติก่อน แล้วใช้หน้ารอบ 1 และรอบ 2 ตามจอผู้คุม</p>
        ${archive ? "<p>ใช้คำช่วยจำเพื่อซ้อมก่อนอัด เมื่ออัด T0 ให้อ่านบทเต็มตามจอผู้พูด</p>" : ""}
        <p>ทำตามคำกำกับในวงเล็บเหลี่ยม สำหรับ T2 ให้พิมพ์ใบโน้ตจากเครื่องอัดตามรหัสผู้พูด</p>
        <div class="contents">${pages.join("")}</div><footer>${READING_VERSION}</footer></section>`;
      const topics = selected.map(([id, title]) => {
        const plan = buildPlan("N01", id);
        const { paragraphs, keywords } = READINGS[id];
        const opening = `<section class="sheet baseline" id="topic-${id}">${header(id, title, "T0 อ่านปกติ")}
          ${keywords ? `<aside>คำช่วยจำตอนซ้อม · ${escape(keywords.join(" → "))}</aside>` : ""}
          ${paragraphs.map(text => "<p>" + escape(text) + "</p>").join("")}
          <footer>${READING_VERSION}</footer></section>`;
        const rounds = [1, 2].map(rep => {
          const byTake = Object.fromEntries(plan.filter(slot => slot.rep === rep).map(slot => [slot.take, slot.steps]));
          const steps = take => byTake[take].filter(step => step.block === "main");
          const canonical = (take, variants) => variants.map(variant => steps(take).find(step => step.variant === variant));
          const gesture = canonical("T1", ["free", "rest", "holding", "self_or_object"]);
          const gaze = canonical("T2", ["camera", "eyes_down", "head_down", "side"]);
          const voice = canonical("T3", ["normal", "slow", "fast", "long_2s", "er", "aa", "um_ack", "repeat_word", "breath"]);
          const quick = byTake.T1.find(step => step.block === "rapid").reading_th;
          return `<section class="sheet round">${header(id, title, "T1–T3 รอบ " + rep)}
            <div class="columns"><div><h2>T1 · มือ</h2>${gesture.map(s => passage(s)).join("")}
            <h2>T2 · การมอง</h2>${gaze.map(s => passage(s, " · " + gazeLocation(s))).join("")}
            <div class="line"><b>ช่วงสลับเร็ว T1/T2</b><p>${escape(quick)}</p></div></div>
            <div><h2>T3 · เสียง</h2>${voice.map((s, i) => i === 0
              ? passage({...s, variant: "normal"}, " · ใช้บรรทัดนี้ทั้งปกติ ช้า และเร็ว")
              : i < 3 ? "" : passage(s)).join("")}</div></div>
            <footer>ตำแหน่งคำสั่งจริงดูจากจอผู้คุม · ${READING_VERSION}</footer></section>`;
        });
        return opening + rounds.join("");
      });
      return `<!doctype html><html lang="th"><meta charset="utf-8"><title>D-071 ${title}</title><style>
      @page {size:A4;margin:14mm 15mm} *{box-sizing:border-box}
      body{margin:0;color:#142647;font:13pt/1.5 "Leelawadee UI",Tahoma,sans-serif}
      .sheet{break-after:page;min-height:264mm;display:flex;flex-direction:column}
      .sheet:last-child{break-after:auto} header{border-bottom:1px solid #335a89;padding-bottom:7px;margin-bottom:12px}
      h1,h2,p{margin:0} h1{font-size:24pt} h2{font-size:15pt;margin:0 0 5px}
      small,footer{font-size:10pt;color:#345980} footer{margin-top:auto;padding-top:14px}
      .baseline>p{font-size:14.5pt;margin:0 0 12px} .cover>p{margin-bottom:9px}
      aside{border-left:3px solid #335a89;background:#edf3f9;padding:6px 10px;margin-bottom:12px;font-size:11pt}
      .contents,.columns{display:grid;grid-template-columns:1fr 1fr;gap:16px 23px}
      .contents{margin-top:14px}.contents ol{list-style:none;margin:0;padding:0}.contents li{margin:4px 0}
      a{color:inherit;text-decoration:none}.line{padding:4px 0;border-bottom:1px solid #b6c7d8;break-inside:avoid}
      .line b{font-size:9.5pt;color:#345980}.line p{font-size:12pt;white-space:pre-line}
      .line + h2{margin-top:8px}.line em{font-style:normal;font-weight:bold;color:#7b4600}
      </style><body>${cover}${topics.join("")}</body></html>`;
    }, archive);
    await page.setContent(book);
    await page.evaluate(() => document.fonts.ready);
    const sections = await page.locator("section.sheet").count();
    const expected = archive ? 46 : 91;
    if (sections !== expected) throw new Error(`Expected ${expected} pages of print material, found ${sections}`);
    await page.pdf({ path: output, preferCSSPageSize: true, printBackground: true });
  } finally {
    await browser.close();
  }
}

if (!process.argv[2]) throw new Error("Provide an output PDF path");
print(path.resolve(process.argv[2]), process.argv.includes("--archive", 3)).catch(error => {
  process.stderr.write(error.stack + "\n");
  process.exitCode = 1;
});
