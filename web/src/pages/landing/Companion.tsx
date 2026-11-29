/* P'Pre walks the landing with the visitor (large screens only, so it never covers phone content or the cookie
   notice): bottom-right, eyes on the pointer, a pose for the part of the page in view, a short tip on click.
   It steps aside where a big P'Pre is already on stage (the hero laptop and the sign-up card), and × hides it for
   good (remembered in this browser). Reduced motion: no slide, PPre keeps still by itself. */
import { useEffect, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { X } from "lucide-react";
import { PPre, type Pose } from "@/v2/PPre";
import { PREF, readPref, writePref } from "@/v2/prefs";

const PARTS: { sel: string; pose: Pose; tip: string }[] = [
  { sel: 'section[aria-label="1 รอบซ้อม ได้ผล 8 เกณฑ์"]', pose: "point", tip: "ซ้อมรอบเดียว ได้ผลครบ 8 เกณฑ์" },
  { sel: "#story", pose: "nod", tip: "แค่ 3 ขั้น: ตั้งหัวข้อ อัด แล้วดูผล" },
  { sel: "#try", pose: "think", tip: "ลองกดชื่อเกณฑ์ดูสิ แต่ละเกณฑ์บอกไม่เหมือนกัน" },
  { sel: "#stage-lights", pose: "celebrate", tip: "ซ้อมสม่ำเสมอ ไฟเวทีก็ติดครบ" },
  { sel: "#skills", pose: "wave", tip: "4 ทักษะที่ผู้ฟังสังเกตได้จริง" },
];
const AWAY = ["#hero", "#start"]; // a big P'Pre is already there

export function Companion() {
  const still = useReducedMotion();
  const [off, setOff] = useState(() => readPref(PREF.companionOff) === "1");
  const [part, setPart] = useState<number | null>(null);
  const [away, setAway] = useState(true);
  const [tip, setTip] = useState(false);
  const [look, setLook] = useState<{ x: number; y: number } | null>(null);

  useEffect(() => {
    if (off) return;
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) { const i = PARTS.findIndex((p) => e.target.matches(p.sel)); if (i >= 0) { setPart(i); setTip(false); } }
    }, { rootMargin: "-45% 0px -45% 0px" });
    PARTS.forEach((p) => { const el = document.querySelector(p.sel); if (el) io.observe(el); });
    const shown = new Set<Element>();
    const io2 = new IntersectionObserver((entries) => {
      for (const e of entries) e.isIntersecting ? shown.add(e.target) : shown.delete(e.target);
      setAway(shown.size > 0);
    }, { threshold: 0.2 });
    AWAY.forEach((s) => { const el = document.querySelector(s); if (el) io2.observe(el); });
    let frame = 0;
    const move = (ev: PointerEvent) => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => setLook({ x: ev.clientX, y: ev.clientY })); };
    window.addEventListener("pointermove", move);
    return () => { io.disconnect(); io2.disconnect(); cancelAnimationFrame(frame); window.removeEventListener("pointermove", move); };
  }, [off]);

  useEffect(() => { if (!tip) return; const id = window.setTimeout(() => setTip(false), 4500); return () => window.clearTimeout(id); }, [tip]);

  const p = part == null ? null : PARTS[part];
  const show = !off && !away && p != null;
  return <AnimatePresence>
    {show && <motion.div key="companion" data-companion className="fixed bottom-6 right-6 z-40 hidden lg:block"
      initial={still ? false : { y: 120, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={still ? { opacity: 0 } : { y: 120, opacity: 0 }}
      transition={{ type: "spring", stiffness: 260, damping: 24 }}>
      <div className="relative">
        <button type="button" onClick={() => setTip((t) => !t)} aria-label={`พี่พรีต์: ${p.tip}`} aria-expanded={tip}
          className="grid size-[5.5rem] place-items-end justify-center rounded-full bg-navy-950/85 pb-1 shadow-lift ring-1 ring-white/15 backdrop-blur transition-transform hover:scale-105 focus-visible:outline-lime">
          <PPre pose={p.pose} size={64} color="white" lookAt={look} say={tip ? p.tip : undefined} saySide="left" sayTone="lime" />
        </button>
        <button type="button" onClick={() => { writePref(PREF.companionOff, "1"); setOff(true); }} aria-label="ซ่อนพี่พรีต์"
          className="absolute -right-1 -top-1 grid size-7 place-items-center rounded-full bg-white text-navy shadow-card ring-1 ring-line hover:bg-surface">
          <X className="size-3.5" />
        </button>
      </div>
    </motion.div>}
  </AnimatePresence>;
}
