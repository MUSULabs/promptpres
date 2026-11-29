/* The hero headline "speaks" like a rehearsal: words type in while a REC clock runs, a filler sound "เอ่อ…" is
   caught (struck through, tagged "เสียงเติม") and replaced by the lime "พร้อม" pill, then a long pause (three dots,
   tagged "หยุดยาว") collapses into "ขึ้นเวที". It shows what the system measures, through the type itself.
   The tags give a time in the clip only, never a length or a threshold.
   Screen readers get the plain headline (sr-only); the animated copy is aria-hidden. A skip button (and Esc) jumps
   to the end, "ฟังอีกครั้ง" replays. Reduced motion: the end state with both tags. */
import { useLayoutEffect, useRef, useState } from "react";
import gsap from "gsap";
import { useReducedMotion } from "motion/react";
import { Play } from "lucide-react";
import { SkipButton } from "@/v2/states";
import { cn } from "@/v2/ui";

const TEXT = "ซ้อมพรีเซนต์ให้พร้อมก่อนขึ้นเวที";
const FILLER_AT = "0:02", PAUSE_AT = "0:04"; // where on the REC clock each moment happens in the timeline below

type State = "waiting" | "playing" | "done";

export function SpokenHeadline({ open, className }: { open: boolean; className?: string }) {
  const still = !!useReducedMotion();
  const root = useRef<HTMLDivElement>(null);
  const tl = useRef<gsap.core.Timeline | null>(null);
  const [state, setState] = useState<State>(still ? "done" : "waiting");
  const [clock, setClock] = useState(0);
  const [run, setRun] = useState(0); // bumps on "ฟังอีกครั้ง"

  useLayoutEffect(() => {
    const el = root.current; if (!el || still) return;
    const ctx = gsap.context(() => {
      // the clip reaches past the line box: Thai marks above and below the line (ขึ้น, ให้, ก่อน) must never be cut off
      // each edge keeps one unit in both states: GSAP would otherwise convert % to px against a parent with no height
      // and start the "typing" already open
      const hidden = { clipPath: "inset(-0.45em 100% -0.35em -0.1em)" }, shown = { clipPath: "inset(-0.45em 0% -0.35em -0.1em)" };
      gsap.set(".sh-word", hidden);
      gsap.set(".sh-filler", { ...hidden, opacity: 1, scale: 1 });
      gsap.set(".sh-strike", { scaleX: 0 });
      gsap.set(".sh-tag", { opacity: 0, scale: 0.6, y: -4 });
      gsap.set(".sh-pill", { opacity: 0, y: -46, rotate: 11, scale: 0.7 }); // on top of its own -3deg (CSS rotate)
      gsap.set(".sh-dot", { opacity: 0, scale: 0 });
      gsap.set(".sh-dots", { width: "auto" });
      if (!open) return;
      setState("playing"); setClock(0);
      const type = () => ({ ...shown, duration: 0.24, ease: "steps(6)" });
      const t = gsap.timeline({ delay: 0.3, onUpdate: () => { if (t.time() < landed) setClock(Math.floor(t.time())); }, onComplete: () => setState("done") })
        .to(".sh-w1", type())
        .to(".sh-w2", type(), "+=0.06")
        .to(".sh-w3", type(), "+=0.06")
        // 1. the filler sound, caught
        .to(".sh-filler", { ...shown, duration: 0.4, ease: "steps(5)" }, "+=0.12")
        .to(".sh-strike", { scaleX: 1, duration: 0.25, ease: "power2.out" }, "+=0.25")
        .to(".sh-tag-filler", { opacity: 1, scale: 1, y: 0, duration: 0.35, ease: "back.out(2.2)" }, "<0.1")
        .to(".sh-filler", { opacity: 0, scale: 0.5, duration: 0.25, ease: "power2.in" }, "+=0.45")
        .to(".sh-pill", { opacity: 1, y: 0, rotate: 0, scale: 1, duration: 0.55, ease: "back.out(1.8)" }, "<0.12")
        // 2. the long pause, caught
        .to(".sh-w4", type(), "+=0.1")
        .to(".sh-dot", { opacity: 1, scale: 1, duration: 0.18, stagger: 0.32, ease: "back.out(3)" }, "+=0.1")
        .to(".sh-tag-pause", { opacity: 1, scale: 1, y: 0, duration: 0.35, ease: "back.out(2.2)" }, "+=0.05")
        .to(".sh-dots", { width: 0, opacity: 0, duration: 0.3, ease: "power2.inOut" }, "+=0.45")
        .to(".sh-w5", type(), "<0.1")
        // landed: the clock stops and the replay button shows; the notes fade a little later
        .call(() => { gsap.set(".sh-word", { clearProps: "clipPath" }); setState("done"); })
        .to(".sh-tag", { opacity: 0, duration: 0.5 }, "+=2");
      const landed = t.duration() - 2.5;
      tl.current = t;
    }, el);
    return () => { tl.current = null; ctx.revert(); };
  }, [open, still, run]);

  const skip = () => { tl.current?.progress(1); setState("done"); };
  const fmt = (s: number) => `0:${String(s).padStart(2, "0")}`;

  return <div ref={root} className={className} data-headline={state}>
    {/* the REC clock while it plays, then a replay button */}
    <div className="mb-3 flex h-11 items-center gap-2 lg:justify-start max-lg:justify-center">
      {state === "playing" && <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-bold tabular-nums ring-1 ring-inset ring-white/20" aria-hidden>
        <span className="size-2 animate-pulse rounded-full bg-[#ff4d6d]" />REC {fmt(clock)}</span>}
      {state === "playing" && <SkipButton fixed={false} label="ข้ามแอนิเมชันหัวข้อ" onSkip={skip} className="min-h-9 px-3 text-xs" />}
      {state === "done" && !still && <button type="button" onClick={() => setRun((n) => n + 1)}
        className="inline-flex min-h-9 items-center gap-1.5 rounded-full px-3 text-xs font-semibold text-white/70 ring-1 ring-inset ring-white/20 transition-colors hover:bg-white/10 hover:text-white">
        <Play className="size-3.5 fill-current" />ฟังอีกครั้ง</button>}
    </div>
    <h1 className="relative text-[2.5rem] font-bold leading-[1.18] tracking-tight sm:text-6xl lg:text-[3.4rem] xl:text-[3.9rem]">
      <span className="sr-only">{TEXT}</span>
      <span aria-hidden className="block">
        <span className="block">
          <span className="sh-word sh-w1 inline-block">ซ้อม</span><span className="sh-word sh-w2 inline-block">พรีเซนต์</span><span className="sh-word sh-w3 inline-block">ให้</span>
        </span>
        <span className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2 sm:mt-3 max-lg:justify-center">
          {/* the filler and the pill share one slot: the pill takes the filler's place */}
          <span className="relative inline-grid place-items-center">
            <span className="sh-filler relative col-start-1 row-start-1 inline-block text-white/45 italic" style={still ? { opacity: 0 } : undefined}>
              เอ่อ…<span className="sh-strike absolute inset-x-0 top-1/2 h-[0.09em] origin-left rounded-full bg-lime" style={still ? { transform: "scaleX(1)" } : undefined} />
            </span>
            <span className="sh-pill col-start-1 row-start-1 inline-block -rotate-3 rounded-full bg-lime px-5 pb-1.5 text-navy sm:px-7">พร้อม</span>
            <Tag className="sh-tag-filler" tone="lime">เสียงเติม · {FILLER_AT}</Tag>
          </span>
          <span className="relative inline-flex items-baseline">
            <span className="sh-word sh-w4 inline-block">ก่อน</span>
            <span className="sh-dots inline-flex overflow-hidden" style={still ? { width: 0, opacity: 0 } : undefined}>
              {[0, 1, 2].map((i) => <span key={i} className="sh-dot inline-block text-white/45">.</span>)}
            </span>
            <span className="sh-word sh-w5 inline-block">ขึ้นเวที</span>
            <Tag className="sh-tag-pause" tone="glass">หยุดยาว · {PAUSE_AT}</Tag>
          </span>
        </span>
      </span>
    </h1>
  </div>;
}

/** A small note that pops under a word: what the system caught and where in the clip. */
function Tag({ children, className, tone }: { children: React.ReactNode; className?: string; tone: "lime" | "glass" }) {
  return <span className={cn("sh-tag pointer-events-none absolute left-1/2 top-[calc(100%+0.3rem)] z-10 -translate-x-1/2 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold not-italic tracking-normal shadow-lift sm:text-sm",
    tone === "lime" ? "bg-lime text-navy" : "bg-white text-navy", className)}>{children}</span>;
}
