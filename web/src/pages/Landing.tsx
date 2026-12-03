/* Landing page "curtain opens, stage lights on" (owner, 23 Nov 2026). Sections and their moving backgrounds:
   curtain → hero (pixel grid + spotlights + dust) → marquee (speeds up with scrolling) → result card splits into
   8 criteria (pinned) → ซ้อม ดูผล ปรับ → 3 steps (flowing light) → try a sample result (quiet pixel grid) →
   stage lights (beams + dust) → skills → start (3D, loaded late) → footer word that fills with lime.
   Smooth scrolling with Lenis. "Reduce motion" turns all of it into still pictures. */
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { motion, useAnimationFrame, useMotionValue, useMotionValueEvent, useReducedMotion, useScroll, useSpring, useTransform, useVelocity } from "motion/react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { Link } from "react-router-dom";
import { ArrowDown, ArrowLeftRight, ArrowRight, LayoutDashboard, Plus, UserRoundPlus, Asterisk, Camera, CheckCircle2, Cookie, FileText, Gauge, GraduationCap, Hand, Info, LifeBuoy, Lock, Mic, PlayCircle, Ruler, ScanFace, ShieldCheck, Sparkles, Star, Timer, Video, type LucideIcon } from "lucide-react";
import { StageLights } from "@/v2/StageLights";
import { AuthCard } from "@/v2/AuthCard";
import { SITE_LINKS } from "@/v2/ContentPage";
import { PREF, readPref, writePref } from "@/v2/prefs";
import type { CriterionCode } from "@/contract";
import { CRITERION_NAME, fmtDuration, SKILLS } from "@/presentation";
import { Button, Chip, Logo, SHORT_NAME, SKILL_OF, SKILL_STYLE, SkillIcon, cn } from "@/v2/ui";
import { PPre } from "@/v2/PPre";
import { LevelBadge, LevelMeter, Radar } from "@/v2/viz";
import { PixelGrid } from "@/v2/fx/PixelGrid";
import { StageBeams } from "@/v2/fx/StageBeams";
import { FlowLight } from "@/v2/fx/FlowLight";
import { Squiggle } from "@/v2/fx/Squiggle";
import { useInView } from "@/v2/fx/useFx";
import { useSmoothScroll } from "@/v2/fx/useSmoothScroll";
import { CurtainIntro } from "./landing/CurtainIntro";
import { Hero } from "./landing/Hero";
import { CardSplit } from "./landing/CardSplit";
import { ScreenRecord, ScreenResult } from "./landing/screens";
import { cheer } from "./landing/cheer";
import { Companion } from "./landing/Companion";
import { META, RESULT } from "@/v2/sample";
import "./landing/landing.css";
import { PATH } from "@/v2/paths";
import { useAccount, useAuth } from "@/auth";

gsap.registerPlugin(ScrollTrigger);

export default function Landing() {
  useSmoothScroll();
  // signed in (reached through /welcome) or local mode: the page points back into the app instead of signing up
  const { state } = useAuth();
  const inApp = !!state && (!!state.user || !state.required);
  const [open, setOpen] = useState(false);
  // the pins measure before the Thai web font swaps in; measure again once it has
  useEffect(() => { let live = true; void document.fonts?.ready.then(() => { if (live) ScrollTrigger.refresh(); }); return () => { live = false; }; }, []);
  return <div id="top" className="bg-navy text-white">
    <CurtainIntro onOpen={() => setOpen(true)} />
    <Header inApp={inApp} />
    <main id="main-content" tabIndex={-1} className="outline-none">
    <Hero open={open} inApp={inApp} />
    <Marquee />
    <CardSplit />
    <BigType />
    <Story />
    <TryIt />
    <StageTeaser />
    {/* the rounded corners show the section above (navy-950), not the page navy */}
    <div className="bg-navy-950">
      <div className="relative z-10 rounded-t-[2.5rem] bg-surface text-ink">
        <Skills />
        <Promise3 />
      </div>
    </div>
    <Start inApp={inApp} />
    </main>
    <Footer />
    <CookieNotice />
    <Companion />
  </div>;
}

/* ---------- Header: hides while scrolling down, comes back on the way up; lime reading progress ---------- */

function Header({ inApp }: { inApp: boolean }) {
  const { scrollY, scrollYProgress } = useScroll();
  const [hidden, setHidden] = useState(false);
  useMotionValueEvent(scrollY, "change", (y) => { const prev = scrollY.getPrevious() ?? 0; setHidden(y > prev && y > 240); });
  const bar = useSpring(scrollYProgress, { stiffness: 120, damping: 30 });
  return <motion.header className="fixed inset-x-0 top-0 z-40 border-b border-white/10 bg-navy-950/70 backdrop-blur-md" animate={{ y: hidden ? "-100%" : "0%" }} transition={{ duration: 0.3 }}
    onFocusCapture={() => setHidden(false)}>
    <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
      <a href="#top" aria-label="PromptPre's หน้าแรก" className="flex min-h-6 items-center"><Logo dark className="h-5 min-[400px]:h-6 sm:h-7" /></a>
      <nav aria-label="ส่วนต่าง ๆ ของหน้านี้" className="hidden items-center gap-7 text-sm font-medium text-white/70 md:flex">
        <a href="#story" className="inline-flex min-h-6 items-center hover:text-white">วิธีใช้</a><a href="#try" className="inline-flex min-h-6 items-center hover:text-white">ตัวอย่างผล</a><a href="#skills" className="inline-flex min-h-6 items-center hover:text-white">8 เกณฑ์</a>
      </nav>
      {inApp ? <Button size="sm" variant="lime" asChild><Link to={PATH.home}><LayoutDashboard />ไปหน้าหลัก</Link></Button> :
      <div className="flex items-center gap-1 sm:gap-2">
        {/* phones get a plain link: two buttons and the logo do not fit beside each other (below 360 px only the start button) */}
        <Link to={PATH.login} className="hidden min-h-9 items-center whitespace-nowrap px-2 text-sm font-medium text-white/80 hover:text-white min-[360px]:inline-flex sm:hidden">เข้าสู่ระบบ</Link>
        <Button size="sm" variant="outlineLight" className="hidden sm:inline-flex" asChild><Link to={PATH.login}>เข้าสู่ระบบ</Link></Button>
        <Button size="sm" variant="lime" asChild><a href="#start" onClick={(e) => cheer(e.currentTarget)}>เริ่มใช้งานฟรี</a></Button>
      </div>}
    </div>
    <motion.div aria-hidden className="h-0.5 origin-left bg-lime" style={{ scaleX: bar }} />
  </motion.header>;
}

/* ---------- Marquee: the 8 criteria; runs faster (and flips direction) with the scroll ---------- */

function Marquee() {
  const items = (Object.keys(CRITERION_NAME) as CriterionCode[]).map((c) => CRITERION_NAME[c]);
  const still = useReducedMotion();
  const { scrollY } = useScroll();
  const speed = useTransform(useSpring(useVelocity(scrollY), { damping: 50, stiffness: 400 }), [-1500, 0, 1500], [-5, 0, 5], { clamp: false });
  const a = useMotionValue(0), b = useMotionValue(-50);
  const dir = useRef(1);
  useAnimationFrame((_, dt) => {
    if (still) return;
    const v = speed.get(); if (v < 0) dir.current = -1; else if (v > 0) dir.current = 1;
    const step = dir.current * (dt / 1000) * (2 + Math.abs(v));
    a.set((((a.get() - step) % 50) - 50) % 50); b.set((((b.get() + step) % 50) - 50) % 50);
  });
  const row = (x: typeof a, cls: string) => <motion.div style={{ x: useTransform(x, (v) => `${v}%`) }} className={cn("flex w-max gap-8 whitespace-nowrap text-lg font-bold", cls)}>
    {[...items, ...items].map((t, i) => <span key={i} className="flex items-center gap-8">{t}<Asterisk className="size-5" /></span>)}
  </motion.div>;
  // The strips repeat each name to loop, so screen readers get the list once from the hidden line instead.
  return <div className="relative z-10 -mt-10 h-36 overflow-hidden sm:h-40">
    <p className="sr-only">8 เกณฑ์: {items.join(" · ")}</p>
    <div aria-hidden className="absolute inset-x-[-5%] top-8 rotate-[2deg] bg-brand py-3">{row(b, "text-white/45")}</div>
    <div aria-hidden className="absolute inset-x-[-5%] top-14 -rotate-[2deg] bg-lime py-3.5 shadow-[0_20px_40px_-20px_rgb(0_0_0/0.6)]">{row(a, "text-navy")}</div>
  </div>;
}

/* ---------- Big outlined words: ซ้อม · ดูผล · ปรับ ---------- */

function BigType() {
  const ref = useRef<HTMLElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start end", "end start"] });
  const a = useTransform(scrollYProgress, [0, 1], ["2%", "-16%"]);
  const b = useTransform(scrollYProgress, [0, 1], ["-16%", "2%"]);
  const rows = [{ x: a, hi: 2 }, { x: b, hi: 1 }, { x: a, hi: 0 }];
  const words = ["ซ้อม", "ดูผล", "ปรับ", "ซ้อม", "ดูผล", "ปรับ"];
  return <section ref={ref} className="overflow-hidden py-14 sm:py-20" aria-label="ซ้อม ดูผล ปรับ แล้วซ้อมอีกครั้ง">
    {rows.map((r, i) => <motion.p key={i} aria-hidden style={{ x: r.x }} className="flex gap-[0.35em] whitespace-nowrap text-[17vw] font-bold leading-[1.15] sm:text-[11vw]">
      {words.map((w, j) => <span key={j} className={cn("relative", j === r.hi || j === r.hi + 3 ? "text-lime" : "text-outline")}>{w}
        {i === 0 && j === 2 && <Squiggle shape="circle" className="absolute -inset-x-[12%] -inset-y-[8%] h-[116%] w-[124%]" width={4} />}
      </span>)}
    </motion.p>)}
    {/* Thai has no spaces between words, so the browser broke this mid-phrase: each phrase stays whole */}
    <p className="mx-auto mt-10 max-w-2xl text-balance px-4 text-center text-lg leading-relaxed text-white/75">
      <span className="inline-block">วงจรเดียวที่ใช้ได้ทุกครั้งก่อนสอบโครงงาน</span><br className="hidden sm:block" />{" "}
      {["ซ้อม", "ดูผลพร้อมหลักฐาน", "ปรับจุดที่ระบบชี้", "แล้วซ้อมอีกรอบ"].map((w, i) => <span key={w} className="inline-flex items-center whitespace-nowrap">
        {i > 0 && <ArrowRight aria-hidden className="mx-1.5 size-4 text-lime" />}<span className={i < 3 ? "font-semibold text-white" : undefined}>{w}</span></span>)}
    </p>
  </section>;
}

/* ---------- Pinned 3-step story (GSAP ScrollTrigger) on flowing light ---------- */

const STEPS = [
  { Icon: FileText, title: "ตั้งหัวข้อและเวลา", text: "อัปโหลดรายงาน PDF ให้ระบบร่างหัวข้อ หรือพิมพ์เอง ตรวจลำดับ แล้วตั้งเวลาเป้าหมาย" },
  { Icon: Camera, title: "อัดคลิปซ้อม", text: "ซ้อมบนเวทีจำลองพร้อมนาฬิกาจับเวลา หรืออัปโหลดคลิปที่มีอยู่แล้ว" },
  { Icon: Gauge, title: "ดูผลพร้อมหลักฐาน", text: "ผล 8 เกณฑ์ แต่ละเกณฑ์มีระดับ 1–4 และเวลาในวิดีโอที่กดไปดูได้ทันที" },
];

function Story() {
  const root = useRef<HTMLElement>(null);
  const [step, setStep] = useState(0);
  const still = useReducedMotion();
  useLayoutEffect(() => {
    // pinning needs room: phones and short screens (laptops at 125-150% scaling) get the plain list
    if (still || !root.current || window.matchMedia("(max-width: 767px), (max-height: 699px)").matches) return;
    const ctx = gsap.context(() => {
      ScrollTrigger.create({ trigger: root.current, start: "top top", end: "+=180%", pin: true, scrub: true,
        onUpdate: (self) => setStep(Math.min(2, Math.floor(self.progress * 3))) });
      gsap.from(".story-screen", { scale: 0.9, y: 40, scrollTrigger: { trigger: root.current, start: "top 80%", end: "top top", scrub: true } });
      gsap.from(".story-word", { yPercent: 100, opacity: 0, stagger: 0.08, duration: 0.6, ease: "power3.out", scrollTrigger: { trigger: root.current, start: "top 70%", once: true } });
    }, root);
    return () => ctx.revert();
  }, [still]);
  return <section id="story" ref={root} className="relative overflow-hidden bg-navy">
    <FlowLight />
    <div className="grid-lines absolute inset-0 opacity-30" />
    <div className="absolute inset-0 bg-navy-950/10" />
    <div className="relative mx-auto grid grid-cols-1 min-h-dvh max-w-6xl items-center gap-10 px-4 py-16 md:grid-cols-2">
      <div>
        <p className="font-semibold text-lime">ใช้งาน 3 ขั้น</p>
        <h2 className="mt-1 text-4xl font-bold leading-tight sm:text-5xl">
          <span className="block overflow-hidden pb-1"><span className="story-word inline-block">จากคลิปซ้อม</span></span>
          <span className="block overflow-hidden pb-1"><span className="story-word inline-block">สู่หลักฐานที่ดูได้จริง</span></span>
        </h2>
        <ol className="mt-8 space-y-3">
          {STEPS.map((s, i) => <li key={s.title}>
            <button type="button" onClick={() => setStep(i)} aria-pressed={step === i} className={cn("flex w-full gap-4 rounded-2xl p-4 text-left transition-all duration-300", step === i ? "bg-white text-ink shadow-lift" : "bg-navy-950/40 text-white/80 backdrop-blur-sm hover:bg-navy-950/55")}>
              <span className={cn("grid size-11 shrink-0 place-items-center rounded-xl", step === i ? "bg-lime text-navy" : "bg-white/10")}><s.Icon className="size-5" /></span>
              <span><b className="text-base">{i + 1}. {s.title}</b><span className={cn("mt-0.5 block text-sm", step === i ? "text-muted" : "text-white/65")}>{s.text}</span></span>
            </button>
          </li>)}
        </ol>
        <div className="mt-6 flex gap-1.5">{STEPS.map((_, i) => <span key={i} className={cn("h-1 rounded-full transition-all", step === i ? "w-10 bg-lime" : "w-4 bg-white/25")} />)}</div>
      </div>
      <div role="img" aria-label={`ภาพตัวอย่างหน้าจอ ขั้นที่ ${step + 1}: ${STEPS[step].title}`} className="story-screen relative mx-auto aspect-[4/3] w-full max-w-[520px] overflow-hidden rounded-panel bg-white text-ink shadow-[0_40px_80px_-30px_rgb(8_7_43/0.7)]">
        <div className="flex items-center gap-1.5 border-b border-line px-4 py-2.5">{[0, 1, 2].map((c) => <span key={c} className="size-2.5 rounded-full bg-brand-100" />)}<span className="ml-3 text-xs text-faint">promptpres.app</span></div>
        <motion.div key={step} initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45, ease: [0.2, 0.7, 0.2, 1] }} className="h-full p-5">
          {step === 0 && <ScreenTopics />}{step === 1 && <ScreenRecord />}{step === 2 && <ScreenResult />}
        </motion.div>
      </div>
    </div>
  </section>;
}

function ScreenTopics() {
  return <div>
    <div className="flex items-center gap-2 text-sm font-semibold"><Timer className="size-4 text-brand" />เวลาเป้าหมาย <Chip tone="lime">10 นาที</Chip></div>
    <ul className="mt-4 space-y-2">
      {RESULT.topics.map((t, i) => <motion.li key={t.id} initial={{ x: 30, opacity: 0 }} animate={{ x: 0, opacity: 1 }} transition={{ delay: 0.1 + i * 0.08 }}
        className="flex items-center gap-3 rounded-xl bg-surface px-3 py-2 text-sm">
        <span className="grid size-6 place-items-center rounded-md bg-brand text-xs font-bold text-white">{t.order}</span>{t.title}<CheckCircle2 className="ml-auto size-4 text-brand" />
      </motion.li>)}
    </ul>
  </div>;
}

/* ---------- Try it: interactive sample result, on a quiet pixel grid ---------- */

function TryIt() {
  const [pick, setPick] = useState<CriterionCode>("S3");
  const c = RESULT.criteria.find((x) => x.code === pick)!;
  return <section id="try" className="relative overflow-hidden bg-navy-950 py-24">
    <PixelGrid intensity="quiet" fade="edges" className="opacity-80 [mask-image:radial-gradient(ellipse_at_center,transparent_25%,black_75%)]" />
    <div className="relative mx-auto max-w-6xl px-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-semibold text-lime">ลองกดดู</p>
          <h2 className="mt-1 text-4xl font-bold sm:text-5xl">ตัวอย่างผลซ้อม 1&nbsp;รอบ</h2>
        </div>
        <p className="max-w-sm text-white/60">กดจุดบนกราฟหรือชื่อเกณฑ์ เพื่อดูว่าแต่ละเกณฑ์บอกอะไร (ข้อมูลตัวอย่าง)</p>
      </div>
      <div className="mt-10 grid grid-cols-1 items-center gap-6 md:grid-cols-2">
        <div className="rounded-panel bg-navy/70 p-4 ring-1 ring-white/10 backdrop-blur-sm">
          <Radar criteria={RESULT.criteria} size={440} active={pick} onPick={setPick} className="mx-auto" dark />
          {/* the graph points need a mouse; these buttons work with a keyboard, a screen reader and small screens */}
          <div role="group" aria-label="เลือกเกณฑ์ที่จะดู" className="mt-3 flex flex-wrap justify-center gap-2">
            {(Object.keys(CRITERION_NAME) as CriterionCode[]).map((code) => <button key={code} type="button" aria-pressed={pick === code} onClick={() => setPick(code)}
              className={cn("min-h-9 rounded-full px-3 text-sm font-semibold transition-colors", pick === code ? "bg-lime text-navy" : "bg-white/10 text-white/80 hover:bg-white/20")}>{SHORT_NAME[code]}</button>)}
          </div>
        </div>
        <motion.div key={pick} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35 }} className="rounded-panel bg-white p-6 text-ink shadow-lift">
          <div className="flex items-start gap-4">
            <SkillIcon skill={SKILL_OF[pick]} className="size-12" />
            <div className="flex-1"><p className="text-sm text-muted">{SKILLS.find((s) => s.key === c.skill)?.label}</p><h3 className="text-xl font-bold sm:text-2xl">{CRITERION_NAME[pick]}</h3></div>
            <LevelBadge level={c.level} big />
          </div>
          <LevelMeter level={c.level} className="mt-5" />
          <p className="mt-2 font-semibold">{c.level != null ? META[pick]?.interpret?.levels[String(c.level)] : "วิเคราะห์ไม่ได้ในรอบนี้"}</p>
          <p className="mt-3 text-sm leading-relaxed text-muted">{META[pick]?.interpret?.explain}</p>
          <div className="mt-5 flex flex-wrap gap-2">{c.evidence.slice(0, 5).map((e, i) => <span key={i} className="inline-flex items-center gap-1 rounded-full bg-brand-50 px-2.5 py-1 text-xs font-semibold text-brand tabular-nums"><PlayCircle className="size-3.5" />{fmtDuration(e.start_s)}</span>)}</div>
        </motion.div>
      </div>
    </div>
  </section>;
}

/* ---------- Stage lights teaser: beams + dust across the section; all 5 lights are on from the start (owner,
   30 Nov 2026) so P'Pre already stands on stage; the buttons let visitors dim them to see how it works ---------- */

function StageTeaser() {
  const [lights, setLights] = useState(5);
  const set = (n: number) => setLights(n);
  return <section id="stage-lights" className="relative overflow-hidden bg-navy-950 pb-24 pt-32">
    <StageBeams lights={lights} spread={90} lampSize={30} strength={0.4} className="opacity-80" />
    <div className="relative mx-auto grid grid-cols-1 max-w-6xl items-center gap-12 px-4 md:grid-cols-2">
      <div>
        <Chip tone="lime">ไฟเวที</Chip>
        <h2 className="mt-4 text-4xl font-bold leading-tight sm:text-5xl">ซ้อมทุกสัปดาห์<br />เวทีของคุณ<span className="text-lime">ยิ่งสว่าง</span></h2>
        <p className="mt-4 max-w-md text-white/70">ซ้อมอย่างน้อย 1 รอบต่อสัปดาห์ ไฟติดเพิ่มทีละดวง ครบ 5 ดวง P'Pre ออกมายืนกลางเวที หายไปสัปดาห์หนึ่ง ไฟแค่หรี่ลง 1 ดวง ไม่ดับหมด กลับมาซ้อมก็สว่างได้อีก</p>
        <p className="mt-3 text-sm text-white/65">นับจากความสม่ำเสมอในการซ้อม ไม่ใช่ระดับผล</p>
        <div className="mt-6 flex flex-wrap items-center gap-3">
          <span className="text-sm text-white/60">ลองกด</span>
          {[1, 2, 3, 4, 5].map((n) => <button key={n} type="button" onClick={() => set(n)} aria-label={`ไฟ ${n} ดวง`} aria-pressed={n <= lights}
            className={cn("grid size-10 place-items-center rounded-full text-sm font-bold transition-colors", n <= lights ? "bg-lime text-navy" : "bg-white/10 text-white/60 hover:bg-white/20")}>{n}</button>)}
        </div>
      </div>
      <StageLights lights={lights} className="ring-1 ring-inset ring-white/10 shadow-[0_40px_120px_-40px_rgb(212_245_60/0.4)]" />
    </div>
  </section>;
}

/* ---------- 4 skills (light band). Speech and body lead (owner, 30 Nov 2026): they are what a video coach can
   show that a friend in the audience can't count for you. Each has a small looping demo from sample data.
   Body copy names only what N1/N2 measure today (hand-still spans, head direction), never the target design. ---------- */

const LEAD_COPY: Record<"speech" | "body", { text: string; notes: [LucideIcon, string][] }> = {
  speech: { text: "ระบบฟังทั้งคลิป จับเสียงเติมอย่าง \u201Cเอ่อ อ่า\u201D คำติดปาก ช่วงที่หยุดนาน และความเร็วในการพูด แล้วบอกเวลาในวิดีโอให้กดฟังซ้ำได้ทันที",
    notes: [[Mic, "เสียงเติมและคำติดปาก"], [Timer, "ช่วงหยุดนาน"], [Gauge, "ความเร็วพูด"]] },
  body: { text: "ระบบดูภาพทุกวินาที นับช่วงที่มือนิ่งนาน และทิศทางที่ศีรษะหันไป (ไม่ใช่การสบตา) ให้เห็นว่าช่วงไหนหันหนีผู้ฟังนานเกินไป",
    notes: [[Hand, "ช่วงที่มือนิ่งนาน"], [ScanFace, "หันหน้าหาผู้ฟัง"], [Video, "ทุกช่วงมีหลักฐาน"]] },
};

function Skills() {
  const lead = SKILLS.filter((s) => s.key === "speech" || s.key === "body");
  const rest = SKILLS.filter((s) => s.key !== "speech" && s.key !== "body");
  return <section id="skills" className="mx-auto max-w-6xl px-4 pb-16 pt-24">
    <p className="flex items-center gap-2 font-semibold text-brand"><Sparkles aria-hidden className="size-4" />8 เกณฑ์ ใน 4 ทักษะ</p>
    <h2 className="mt-1 max-w-3xl text-4xl font-bold leading-tight sm:text-5xl">จุดเด่นคือ<span className="relative inline-block text-brand">เสียง<Squiggle shape="underline" className="absolute -bottom-3 left-0 h-4 w-full" width={6} /></span>และ<span className="text-brand">ท่าทาง</span><br />
      <span className="text-3xl text-muted sm:text-4xl">สิ่งที่ผู้ฟังสังเกตเห็นก่อนเนื้อหา</span></h2>
    <div className="mt-12 grid grid-cols-1 gap-5 md:grid-cols-2">
      {lead.map((s, i) => { const k = s.key as "speech" | "body";
        return <motion.article key={s.key} data-skill-lead={k}
          className={cn("relative flex flex-col overflow-hidden rounded-panel p-6 text-white sm:p-8", k === "speech" ? "bg-brand-gradient shadow-glow" : "bg-navy shadow-lift")}
          initial={{ opacity: 0, y: 40 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-60px" }} transition={{ type: "spring", stiffness: 120, damping: 16, delay: i * 0.1 }}>
          <div className="flex items-center justify-between gap-3">
            <SkillIcon skill={s.key} inverted className="size-12" />
            <Chip tone="lime"><Star aria-hidden />จุดเด่น</Chip>
          </div>
          <h3 className="mt-5 text-3xl font-bold">{s.label}</h3>
          <p className="mt-2 text-white/75">{LEAD_COPY[k].text}</p>
          <div className="my-6 rounded-2xl bg-navy-950/35 p-4 ring-1 ring-inset ring-white/10">{k === "speech" ? <SpeechDemo /> : <BodyDemo />}</div>
          <ul className="mt-auto grid gap-2 sm:grid-cols-3">{LEAD_COPY[k].notes.map(([I, t]) =>
            <li key={t} className="flex items-center gap-2 rounded-xl bg-white/10 px-3 py-2 text-sm font-medium"><I aria-hidden className="size-4 shrink-0 text-lime" />{t}</li>)}</ul>
          <p className="mt-4 flex items-start gap-1.5 text-xs text-white/60"><CheckCircle2 aria-hidden className="mt-px size-3.5 shrink-0" />{s.codes.length} เกณฑ์: {s.codes.map((c) => CRITERION_NAME[c]).join(" · ")}</p>
        </motion.article>; })}
    </div>
    <div className="mt-5 grid grid-cols-1 gap-5 md:grid-cols-2">
      {rest.map((s, i) => <motion.div key={s.key} className="flex items-start gap-4 rounded-card bg-white p-5 shadow-card"
        initial={{ opacity: 0, y: 24 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: 0.1 + i * 0.08 }}>
        <SkillIcon skill={s.key} className="size-11 shrink-0" />
        <div className="min-w-0"><h3 className="text-lg font-bold">{s.label} <span className="text-sm font-medium text-faint">· {s.codes.length} เกณฑ์</span></h3>
          <p className="text-sm text-muted">{SKILL_STYLE[s.key].tagline}</p>
          <ul className="mt-2 flex flex-wrap gap-1.5">{s.codes.map((c) => <li key={c}><Chip tone="soft"><CheckCircle2 aria-hidden />{CRITERION_NAME[c]}</Chip></li>)}</ul></div>
      </motion.div>)}
    </div>
  </section>;
}

/** Sample waveform: one filler sound and one long pause are marked, a playhead sweeps across (sample data). */
function SpeechDemo() {
  const still = useReducedMotion();
  const bars = [5, 9, 6, 12, 8, 14, 7, 10, 4, 3, 0, 0, 0, 0, 6, 11, 8, 13, 9, 5, 10, 7, 12, 6, 9, 4];
  const filler = 8; // the "เอ่อ" bar
  return <figure aria-label="ตัวอย่างคลื่นเสียง: ระบบจับเสียงเติม 1 ครั้งและช่วงหยุดนาน 1 ช่วง (ข้อมูลตัวอย่าง)">
    <div className="relative flex h-20 items-center gap-[3px]">
      {bars.map((h, i) => <span key={i} className={cn("flex-1 origin-center rounded-full", i === filler ? "bg-lime" : h ? "bg-white/70" : "bg-transparent", !still && h > 0 && "pp-bar")}
        style={{ height: `${h ? 18 + h * 5 : 0}%`, animationDelay: `${i * 0.06}s` }} />)}
      <span aria-hidden className="absolute bottom-0 left-[37%] right-[44%] top-0 rounded-lg border border-dashed border-lime/70" />
      {!still && <span aria-hidden className="pp-sweep pointer-events-none absolute inset-0"><span className="absolute inset-y-0 left-0 w-0.5 rounded bg-lime shadow-[0_0_12px_var(--color-lime)]" /></span>}
    </div>
    <figcaption className="mt-3 flex flex-wrap gap-2 text-xs font-semibold">
      <span className="inline-flex items-center gap-1 rounded-full bg-lime px-2 py-0.5 text-navy"><Mic aria-hidden className="size-3" />เสียงเติม · 0:08</span>
      <span className="inline-flex items-center gap-1 rounded-full bg-white/15 px-2 py-0.5"><Timer aria-hidden className="size-3" />หยุดนาน · 0:10</span>
    </figcaption>
  </figure>;
}

/** Sample head direction, one cell per second, and one hand-still span (sample data). */
function BodyDemo() {
  const still = useReducedMotion();
  const dirs = "FFFFFSSFFFFFFDDDFFFFFFSFFFFF"; // F front, S side, D down
  return <figure aria-label="ตัวอย่างทิศทางศีรษะทุกวินาที และช่วงที่มือนิ่งนาน (ข้อมูลตัวอย่าง)">
    <p className="flex items-center gap-1.5 text-xs text-white/65"><ScanFace aria-hidden className="size-3.5" />ทิศทางศีรษะ ทุก 1 วินาที</p>
    <div className="relative mt-2 flex h-8 gap-[3px]">
      {[...dirs].map((d, i) => <span key={i} className={cn("flex-1 rounded-[4px]", d === "F" ? "bg-lime" : d === "S" ? "bg-white/35" : "bg-white/10 ring-1 ring-inset ring-white/30")} />)}
      {!still && <span aria-hidden className="pp-sweep pointer-events-none absolute inset-x-0 -bottom-1 -top-1"><span className="absolute inset-y-0 left-0 w-0.5 rounded bg-white shadow-[0_0_10px_white]" /></span>}
    </div>
    <p className="mt-4 flex items-center gap-1.5 text-xs text-white/65"><Hand aria-hidden className="size-3.5" />ช่วงที่มือนิ่งนาน</p>
    <div className="relative mt-2 h-3 rounded-full bg-white/10"><span className="absolute inset-y-0 left-[46%] w-[22%] rounded-full bg-white/60" /></div>
    <figcaption className="mt-3 flex flex-wrap gap-2 text-xs font-semibold">
      <span className="inline-flex items-center gap-1 rounded-full bg-lime px-2 py-0.5 text-navy"><ScanFace aria-hidden className="size-3" />หันหน้า</span>
      <span className="inline-flex items-center gap-1 rounded-full bg-white/15 px-2 py-0.5"><ArrowLeftRight aria-hidden className="size-3" />หันข้าง</span>
      <span className="inline-flex items-center gap-1 rounded-full bg-white/5 px-2 py-0.5 ring-1 ring-inset ring-white/30"><ArrowDown aria-hidden className="size-3" />ก้มหน้า</span>
    </figcaption>
  </figure>;
}

function Promise3() {
  const items = [
    { Icon: Gauge, title: "ระดับมาจากเกณฑ์ที่กำหนดไว้", text: "โค้ช AI ช่วยสรุปคำแนะนำ แต่ไม่ได้เป็นผู้ตัดสินระดับ" },
    { Icon: Video, title: "ทุกระดับมีหลักฐาน", text: "กดเวลาเพื่อข้ามไปดูช่วงนั้นในวิดีโอได้ทันที" },
    { Icon: ShieldCheck, title: "วิดีโอลบเองอัตโนมัติ", text: "Guest 7 วัน สมาชิก 30 วัน" },
  ];
  return <section className="mx-auto max-w-6xl px-4 pb-24">
    <div className="grid grid-cols-1 gap-4 md:grid-cols-3">{items.map((x, i) => <motion.div key={x.title} className="flex gap-4 rounded-card bg-white p-5 shadow-card"
      initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.08 }}>
      <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-lime text-navy"><x.Icon className="size-5" /></span>
      <div><b>{x.title}</b><p className="mt-0.5 text-sm text-muted">{x.text}</p></div></motion.div>)}</div>
  </section>;
}

/* ---------- Start: sign-up card with P'Pre on a lit podium ---------- */

function Start({ inApp }: { inApp: boolean }) {
  const [cardActive, setCardActive] = useState(false);
  return <section id="start" className="bg-navy-gradient relative overflow-hidden py-24">
    <div className="grid-lines absolute inset-0 [mask-image:radial-gradient(ellipse_at_center,black_20%,transparent_70%)]" />
    {/* items-start: the sign-up card changes height when switching login/register; centring made the other column jump */}
    <div className="relative mx-auto grid grid-cols-1 max-w-6xl items-start gap-12 px-4 md:grid-cols-2">
      <div className="md:pt-6">
        <h2 className="text-4xl font-bold leading-tight sm:text-6xl md:text-5xl lg:text-6xl">พร้อมซ้อมแล้ว<br /><span className="text-lime">เริ่มได้ใน 1&nbsp;คลิก</span></h2>
        <p className="mt-4 max-w-md text-white/70">ทดลองใช้ได้ทันทีโดยไม่ต้องสมัคร ถ้าสมัครภายหลัง ประวัติการซ้อมจะย้ายไปอยู่ในบัญชีให้</p>
        {/* decoration only from md: on phones the sign-up card stays in view after "เริ่มใช้งานฟรี" */}
        <div className="relative mt-6 hidden h-[380px] md:block"><StageMascot pointAtCard={cardActive} /></div>
      </div>
      <motion.div initial={{ y: 30, opacity: 0 }} whileInView={{ y: 0, opacity: 1 }} viewport={{ once: true }} transition={{ duration: 0.6 }}
        onPointerEnter={() => setCardActive(true)} onPointerLeave={() => setCardActive(false)}
        onFocusCapture={() => setCardActive(true)} onBlurCapture={() => setCardActive(false)}>
        {inApp ? <SignedInCard /> : <AuthCard className="mx-auto" next={PATH.new} />}
      </motion.div>
    </div>
  </section>;
}

/** In place of the sign-up form for someone already signed in: who they are and the two ways back into the app. */
function SignedInCard() {
  const { user, name, isGuest } = useAccount();
  return <div data-signed-in-card className="mx-auto w-full max-w-md rounded-panel bg-white p-6 text-ink shadow-[0_40px_80px_-30px_rgb(0_0_0/0.6)] sm:p-8">
    <Logo className="mb-6 h-6" />
    <div className="flex items-center gap-4">
      <span aria-hidden className="grid size-14 shrink-0 place-items-center rounded-2xl bg-brand-gradient text-2xl font-bold text-white">{[...name.trim()][0]?.toUpperCase() ?? "G"}</span>
      <div className="min-w-0"><p className="flex items-center gap-1.5 text-sm text-muted"><CheckCircle2 aria-hidden className="size-4 text-brand" />{user ? "เข้าสู่ระบบอยู่แล้ว" : "ใช้งานในเครื่องนี้"}</p>
        <p className="truncate text-xl font-bold">{name}</p></div>
    </div>
    <div className="mt-6 grid gap-2">
      <Button size="lg" asChild><Link to={PATH.home}><LayoutDashboard />ไปหน้าหลัก</Link></Button>
      <Button size="lg" variant="soft" asChild><Link to={PATH.new}><Plus />เริ่มซ้อมรอบใหม่</Link></Button>
    </div>
    {isGuest && <p className="mt-4 flex items-start gap-1.5 rounded-2xl bg-lime/30 px-4 py-3 text-sm text-navy"><UserRoundPlus aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span>คุณกำลังใช้แบบ Guest <Link to={PATH.register} className="font-semibold underline">สมัครสมาชิก</Link> เพื่อเก็บประวัติรอบซ้อมไว้ต่อ</span></p>}
  </div>;
}

const MASCOT_LINES = ["ซ้อมรอบแรกกันเลย!", "ไม่ต้องสมัครก็ลองได้", "ทุกระดับมีหลักฐานให้ดู", "ไม่มีคะแนนรวม ไม่มีเกรด"];

/** P'Pre on a lime-lit podium: the eyes follow the pointer, the bubble changes every few seconds, and P'Pre points
    at the sign-up card while it has the pointer or focus. Reduced motion: one line, nothing rotates. */
function StageMascot({ pointAtCard }: { pointAtCard: boolean }) {
  const still = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  const [line, setLine] = useState(0);
  const [look, setLook] = useState<{ x: number; y: number } | null>(null);
  const seen = useInView(ref, "0px");
  useEffect(() => {
    if (still || !seen) return;
    const id = window.setInterval(() => setLine((n) => (n + 1) % MASCOT_LINES.length), 3500);
    return () => window.clearInterval(id);
  }, [still, seen]);
  useEffect(() => {
    if (!seen) return;
    let frame = 0;
    const move = (e: PointerEvent) => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => setLook({ x: e.clientX, y: e.clientY })); };
    window.addEventListener("pointermove", move);
    return () => { cancelAnimationFrame(frame); window.removeEventListener("pointermove", move); };
  }, [seen]);
  const bits: { cls: string; d: string; shape: string }[] = [
    { cls: "left-[8%] top-[10%] size-5 rounded-full bg-lime", d: "0s", shape: "dot" },
    { cls: "right-[10%] top-[16%] h-3 w-8 rotate-12 rounded-full bg-white/80", d: "1.1s", shape: "bar" },
    { cls: "left-[16%] bottom-[30%] size-9 rounded-full border-[6px] border-lime", d: "0.6s", shape: "ring" },
    { cls: "right-[16%] bottom-[24%] size-4 rotate-45 rounded-[3px] bg-white", d: "1.8s", shape: "diamond" },
    { cls: "left-[44%] top-[4%] h-2.5 w-6 -rotate-12 rounded-full bg-lime/80", d: "2.4s", shape: "bar2" },
  ];
  return <div ref={ref} className="absolute inset-0">
    {bits.map((b) => <span key={b.shape} aria-hidden className={cn("absolute", !still && "animate-float", b.cls)} style={{ animationDelay: b.d }} />)}
    {/* podium with its own pool of light */}
    <div aria-hidden className="absolute bottom-10 left-1/2 h-56 w-72 -translate-x-1/2 bg-[radial-gradient(ellipse_at_bottom,rgb(212_245_60/0.28),transparent_70%)]" />
    <div aria-hidden className="absolute bottom-4 left-1/2 h-12 w-72 -translate-x-1/2 rounded-[50%] bg-white/10 ring-1 ring-inset ring-white/20" />
    <div aria-hidden className="absolute bottom-7 left-1/2 h-6 w-56 -translate-x-1/2 rounded-[50%] bg-lime/30 blur-md" />
    <div className="absolute bottom-9 left-1/2 -translate-x-1/2">
      <PPre pose={pointAtCard ? "point" : "wave"} size={230} color="white" label="พี่พรีต์ยืนรอบนเวที" lookAt={look}
        say={pointAtCard ? "กดปุ่มนี้ได้เลย!" : MASCOT_LINES[still ? 0 : line]} sayTone="lime" saySide="right" />
    </div>
  </div>;
}

/* ---------- Footer: the big outlined word fills with lime as the page ends ---------- */

const FOOTER_ICON: Record<string, LucideIcon> = { [PATH.about]: Info, [PATH.how]: Ruler, [PATH.help]: LifeBuoy, [PATH.privacy]: Lock };

function Footer() {
  const ref = useRef<HTMLElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start end", "end end"] });
  const fill = useTransform(scrollYProgress, [0.2, 1], ["0%", "100%"]);
  const bg = useTransform(fill, (f) => `linear-gradient(90deg, var(--color-lime) ${f}, transparent ${f})`);
  return <footer ref={ref} className="overflow-hidden bg-navy-950 pb-16 lg:pb-0">
    {/* the links sit above the giant word: its tall line box used to cover them and swallow every click */}
    <div className="relative z-10 mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 pt-12 text-sm text-white/60">
      <a href="#top" aria-label="กลับขึ้นด้านบน" className="rounded-lg focus-visible:outline-lime"><Logo dark className="h-6" /></a>
      <nav aria-label="ลิงก์เว็บไซต์" className="-mx-2 flex flex-wrap gap-x-1 gap-y-1">{SITE_LINKS.map((l) => { const I = FOOTER_ICON[l.to] ?? Info;
        return <Link key={l.to} to={l.to} className="inline-flex min-h-11 items-center gap-1.5 rounded-full px-3 font-medium transition-colors hover:bg-white/10 hover:text-white focus-visible:outline-lime"><I aria-hidden className="size-4 text-lime/80" />{l.label}</Link>; })}</nav>
      <p className="flex items-center gap-1.5"><GraduationCap aria-hidden className="size-4" />โครงงานวิทยาการคอมพิวเตอร์ มหาวิทยาลัยพะเยา</p>
    </div>
    <motion.p aria-hidden style={{ backgroundImage: bg }} className="text-outline pointer-events-none -mb-[0.16em] mt-6 select-none whitespace-nowrap bg-clip-text text-center text-[18vw] font-bold leading-none tracking-tight">PromptPre's</motion.p>
  </footer>;
}

/* ---------- Cookie notice (only the login cookie: an info strip, not a consent wall) ---------- */

function CookieNotice() {
  const [seen, setSeen] = useState(() => readPref(PREF.cookieSeen) === "1");
  // waits until the visitor has scrolled past most of the hero, so it never covers the hero buttons on a short phone
  const [ready, setReady] = useState(false);
  const { scrollY } = useScroll();
  useMotionValueEvent(scrollY, "change", (y) => { if (y > window.innerHeight * 0.6) setReady(true); });
  if (seen || !ready) return null;
  return <motion.div initial={{ y: 40, opacity: 0 }} animate={{ y: 0, opacity: 1 }} role="region" aria-label="การใช้คุกกี้"
    className="fixed inset-x-3 bottom-4 z-50 mx-auto flex max-w-2xl flex-wrap items-center gap-3 rounded-2xl bg-white p-4 text-sm text-ink shadow-lift sm:flex-nowrap">
    <span className="hidden size-10 shrink-0 place-items-center rounded-xl bg-lime text-navy sm:grid"><Cookie className="size-5" /></span>
    <p className="min-w-0 flex-1 text-muted">เราใช้คุกกี้เพียงตัวเดียวเพื่อจำการเข้าสู่ระบบ ไม่มีคุกกี้ติดตามหรือโฆษณา <Link to={`${PATH.privacy}#cookie`} className="font-semibold text-brand hover:underline">อ่านเพิ่ม</Link></p>
    <Button size="sm" onClick={() => { writePref(PREF.cookieSeen, "1"); setSeen(true); }}>เข้าใจแล้ว</Button>
  </motion.div>;
}
