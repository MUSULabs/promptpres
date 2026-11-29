/* Landing hero: "curtain opens, stage lights come on, the rehearsal starts". Layers, back to front:
   pixel grid → blue glow → 5 spotlights with dust (visitors can switch them) → the headline that "speaks" and
   catches its own filler sound and long pause (SpokenHeadline) → a laptop showing the app with sample data
   (HeroDevice: record → analyse → result).
   Wide, tall screens: the hero pins while you scroll and the scroll walks the laptop through the three steps
   (a "ข้ามช่วงนี้" button jumps past). Other screens: the steps change by themselves until a step is picked.
   Reduced motion: no pin, no timer, the result step. */
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { motion, useReducedMotion } from "motion/react";
import { ArrowDown, ArrowRight, Mic, PlayCircle, Plus, ScanFace, Timer, type LucideIcon } from "lucide-react";
import type { CriterionCode } from "@/contract";
import { CRITERION_NAME } from "@/presentation";
import { Link } from "react-router-dom";
import { Button, Chip } from "@/v2/ui";
import { PATH } from "@/v2/paths";
import { PixelGrid } from "@/v2/fx/PixelGrid";
import { StageBeams } from "@/v2/fx/StageBeams";
import { playClick } from "@/v2/prefs";
import { scrollToY } from "@/v2/fx/useSmoothScroll";
import { SpokenHeadline } from "./SpokenHeadline";
import { HeroDevice } from "./HeroDevice";
import { cheer } from "./cheer";

gsap.registerPlugin(ScrollTrigger);

/** What the system catches, named by the criterion it belongs to (owner, 30 Nov 2026: in place of 8 / 4 / 0). */
const CATCHES: { Icon: LucideIcon; code: CriterionCode; text: string }[] = [
  { Icon: Mic, code: "S3", text: "เสียงเติม เอ่อ อ่า" },
  { Icon: Timer, code: "S2", text: "หยุดพูดนาน" },
  { Icon: ScanFace, code: "N2", text: "หันหน้าหาผู้ฟัง" },
];
/** Pin only where the two columns sit side by side and the laptop fits on screen (layout breakpoints, not data). */
const PIN_MEDIA = "(min-width: 1024px) and (min-height: 700px)";

/** `inApp`: a signed-in visitor (via /welcome) gets "start a new round" instead of the sign-up call. */
export function Hero({ open, inApp = false }: { open: boolean; inApp?: boolean }) {
  const still = !!useReducedMotion();
  const root = useRef<HTMLElement>(null);
  const trigger = useRef<ScrollTrigger | null>(null);
  const [lights, setLights] = useState(0);
  const [played, setPlayed] = useState(false); // the opening light-up has finished, visitors may play
  const [pinned] = useState(() => !still && typeof window !== "undefined" && window.matchMedia(PIN_MEDIA).matches);
  const [step, setStep] = useState(still ? 2 : 0);
  const [auto, setAuto] = useState(!still && !pinned);

  // lights come on one by one when the curtain opens
  useEffect(() => {
    if (!open) return;
    if (still) { setLights(5); setPlayed(true); return; }
    const ids = [1, 2, 3, 4, 5].map((n) => window.setTimeout(() => { setLights(n); playClick(n - 1); if (n === 5) setPlayed(true); }, 350 + n * 260));
    return () => ids.forEach(window.clearTimeout);
  }, [open, still]);

  // entrance: text fades up, the laptop rises from the stage floor and its screen "turns on"
  useLayoutEffect(() => {
    if (!root.current || still) return;
    const ctx = gsap.context(() => {
      gsap.set(".hero-fade", { opacity: 0, y: 18 });
      gsap.set(".hero-device-in", { opacity: 0, y: 140 });
      if (!open) return;
      gsap.to(".hero-fade", { opacity: 1, y: 0, duration: 0.6, stagger: 0.12, delay: 0.5, ease: "power2.out" });
      gsap.to(".hero-device-in", { opacity: 1, y: 0, duration: 1.1, delay: 0.7, ease: "power3.out" });
      gsap.fromTo(".hero-sweep", { xPercent: 0, opacity: 1 }, { xPercent: 520, duration: 1.1, delay: 1.5, ease: "power2.inOut", onComplete() { gsap.set(".hero-sweep", { opacity: 0 }); } });
    }, root);
    return () => ctx.revert();
  }, [open, still]);

  // wide screens: pin the hero and let the scroll walk the laptop through the steps, straightening it as it goes
  useLayoutEffect(() => {
    if (!pinned || !root.current) return;
    const ctx = gsap.context(() => {
      const tl = gsap.timeline({ scrollTrigger: { trigger: root.current, start: "top top", end: "+=140%", pin: true, scrub: 0.6,
        onUpdate: (self) => setStep(Math.min(2, Math.floor(self.progress * 3))) } });
      tl.fromTo(".hero-laptop", { rotateX: 16, rotateY: -18, scale: 0.94 }, { rotateX: 0, rotateY: 0, scale: 1.04, ease: "none" });
      trigger.current = tl.scrollTrigger ?? null;
    }, root);
    return () => { trigger.current = null; ctx.revert(); };
  }, [pinned]);

  // other screens: the steps change by themselves until the visitor picks one
  useEffect(() => {
    if (!auto || !open) return;
    const id = window.setInterval(() => setStep((s) => (s + 1) % 3), 3500);
    return () => window.clearInterval(id);
  }, [auto, open]);

  const pick = (i: number) => {
    setAuto(false); setStep(i);
    const st = trigger.current;
    if (st) scrollToY(st.start + (st.end - st.start) * ((i + 0.5) / 3));
  };
  // past the pin and the hero itself, to the next part (the header is 64 px)
  const skipPin = () => { const st = trigger.current; if (st && root.current) scrollToY(st.end + root.current.offsetHeight - 64); };
  const toggle = (i: number) => { const n = lights === i + 1 ? i : i + 1; setLights(n); playClick(i); };

  return <section id="hero" ref={root} className="relative flex min-h-[100svh] flex-col overflow-hidden bg-navy-950 text-white">
    <PixelGrid fade="bottom" />
    <div aria-hidden className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_50%_45%_at_68%_55%,color-mix(in_srgb,var(--color-brand)_40%,transparent),transparent_75%)]" />
    <StageBeams lights={lights} onToggle={played ? toggle : undefined} spread={170} className="z-[1] top-16" lampSize={40} />

    {/* the empty top padding lets clicks through to the lamps; the columns stay clickable */}
    <div className="pointer-events-none relative z-10 mx-auto grid w-full max-w-6xl flex-1 items-center gap-14 px-4 pb-24 pt-[clamp(9rem,19vh,10.5rem)] *:pointer-events-auto lg:grid-cols-[1.08fr_1fr] lg:gap-8 lg:pb-16">
      <div className="text-center lg:text-left">
        <motion.p className="mb-5 text-xs font-semibold text-lime/80" initial={{ opacity: 0 }} animate={{ opacity: played ? 1 : 0 }}>ลองกดดวงไฟด้านบน</motion.p>
        <Chip tone="glass" className="hero-fade"><span className="size-1.5 rounded-full bg-lime" />โค้ชซ้อมนำเสนอสำหรับนักศึกษามหาวิทยาลัย</Chip>
        <SpokenHeadline open={open} className="mt-4" />
        <p className="hero-fade mx-auto mt-8 max-w-xl text-base leading-relaxed text-white/70 sm:text-lg lg:mx-0">
          อัดคลิปซ้อมจากเบราว์เซอร์ แล้วรับผล 8 เกณฑ์ ครอบคลุมเนื้อหา การพูด ภาษากาย และเวลา ทุกระดับมีหลักฐานในวิดีโอที่กดดูได้
        </p>
        <div className="hero-fade mt-8 flex flex-wrap justify-center gap-3 lg:justify-start">
          {inApp ? <Button size="lg" variant="lime" asChild><Link to={PATH.new}><Plus />เริ่มซ้อมรอบใหม่</Link></Button>
            : <Button size="lg" variant="lime" asChild><a href="#start" onClick={(e) => cheer(e.currentTarget)}>เริ่มใช้งานฟรี <ArrowRight /></a></Button>}
          <Button size="lg" variant="outlineLight" asChild><a href="#try"><PlayCircle />ดูตัวอย่างผล</a></Button>
        </div>
        <div className="hero-fade mx-auto mt-8 max-w-xl border-t border-white/10 pt-6 lg:mx-0">
          <p className="text-xs font-semibold text-white/55">ระบบจับให้ เช่น</p>
          <ul className="mt-2.5 flex flex-wrap justify-center gap-2 lg:justify-start" aria-label="ตัวอย่างสิ่งที่ระบบจับได้">
            {CATCHES.map(({ Icon, code, text }) => <li key={code} title={CRITERION_NAME[code]}
              className="inline-flex items-center gap-2 rounded-full bg-white/[0.08] py-1.5 pl-1.5 pr-3.5 text-sm font-medium ring-1 ring-inset ring-white/15 backdrop-blur">
              <span className="grid size-7 place-items-center rounded-full bg-lime text-navy"><Icon aria-hidden className="size-3.5" /></span>{text}</li>)}
            <li><a href="#try" className="inline-flex min-h-10 items-center gap-1 rounded-full px-3 text-sm font-semibold text-lime hover:bg-white/10">
              <Plus aria-hidden className="size-4" />อีก 5 เกณฑ์</a></li>
          </ul>
        </div>
      </div>
      <div className="hero-device-in mx-auto w-full max-w-[560px] [perspective:1600px]">
        <HeroDevice step={step} onPick={pick} />
        {pinned && <button type="button" onClick={skipPin}
          className="mx-auto mt-3 flex min-h-9 items-center gap-1.5 rounded-full px-3 text-xs font-semibold text-white/60 hover:text-white">
          ข้ามช่วงนี้ <ArrowDown className="size-3.5" /></button>}
      </div>
    </div>

    {/* stage floor under the laptop */}
    <div aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 z-[2] h-40">
      <div className="absolute inset-x-0 bottom-0 h-24 bg-gradient-to-t from-navy-950 to-transparent" />
      <div className="absolute bottom-8 left-1/2 h-16 w-[min(90vw,780px)] -translate-x-1/2 rounded-[50%] bg-[radial-gradient(closest-side,var(--color-lime),transparent)] transition-opacity duration-500 lg:left-[72%]" style={{ opacity: 0.06 + (lights / 5) * 0.26 }} />
      <div className="absolute bottom-12 left-1/2 h-px w-[min(94vw,980px)] -translate-x-1/2 bg-gradient-to-r from-transparent via-white/40 to-transparent" />
    </div>
  </section>;
}
