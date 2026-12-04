/* The hero laptop: a CSS laptop that shows the app with sample data, in three steps (record → analyse → result).
   The hero decides the step (scroll position, a timer, or these buttons). P'Pre peeks from the right edge and
   reacts to each step; on the result step three notes spring out around the laptop. Everything inside is one
   labelled image; the step buttons are the way through it without scrolling. */
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { BarChart3, Loader2, Play, Video } from "lucide-react";
import { PPre, type Pose } from "@/v2/PPre";
import { cn } from "@/v2/ui";
import { LevelBadge } from "@/v2/viz";
import { fmtDuration } from "@/presentation";
import { RESULT } from "@/v2/sample";
import { ScreenAnalyse, ScreenRecord, ScreenResult } from "./screens";

const S3 = RESULT.criteria.find((c) => c.code === "S3")!;
export const STEPS: { key: string; label: string; Icon: typeof Video; said: string; pose: Pose }[] = [
  { key: "record", label: "อัด", Icon: Video, said: "กำลังอัดคลิปซ้อมจากเบราว์เซอร์ พร้อมตรวจแสง เสียง และมือ", pose: "speak" },
  { key: "analyse", label: "วิเคราะห์", Icon: Loader2, said: "กำลังวิเคราะห์ 8 เกณฑ์ใน 4 ทักษะ", pose: "timing" },
  { key: "result", label: "ผล", Icon: BarChart3, said: `ผล 8 เกณฑ์ เช่น เสียงเติม ระดับ ${S3.level} พร้อมเวลาหลักฐานในวิดีโอ ไม่มีคะแนนรวม`, pose: "celebrate" },
];

export function HeroDevice({ step, onPick, className }: { step: number; onPick: (i: number) => void; className?: string }) {
  const still = useReducedMotion();
  const s = STEPS[step];
  return <div className={cn("relative isolate", className)}>
    <div className="hero-laptop relative [transform-style:preserve-3d]" role="img" aria-label={`ภาพตัวอย่างหน้าจอ (ข้อมูลตัวอย่าง): ${s.said}`} data-hero-step={s.key}>
      {/* screen */}
      <div className="relative rounded-t-[1.4rem] bg-navy-950 p-2.5 shadow-[0_50px_100px_-30px_rgb(0_0_0/0.75)] ring-1 ring-white/15 sm:p-3">
        <div className="relative aspect-[16/11] overflow-hidden rounded-xl bg-white text-ink">
          <div className="flex items-center gap-1.5 border-b border-line px-3 py-2">{[0, 1, 2].map((c) => <span key={c} className="size-2 rounded-full bg-brand-100" />)}
            <span className="ml-2 rounded-full bg-surface px-3 py-0.5 text-[11px] text-faint">promptpres.app</span>
            <span className="ml-auto rounded-full bg-lime/60 px-2 py-0.5 text-[11px] font-semibold text-navy">ข้อมูลตัวอย่าง</span></div>
          <div className="h-[calc(100%-2.25rem)] p-3 sm:p-4">
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={s.key} className="h-full [&>*]:!h-full" initial={still ? false : { opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }}
                exit={still ? undefined : { opacity: 0, y: -14 }} transition={{ duration: 0.35, ease: [0.2, 0.7, 0.2, 1] }}>
                {step === 0 && <ScreenRecord />}{step === 1 && <ScreenAnalyse />}{step === 2 && <ScreenResult />}
              </motion.div>
            </AnimatePresence>
          </div>
          {/* a light sweep when the screen "turns on" */}
          <span aria-hidden className="hero-sweep pointer-events-none absolute inset-y-0 -left-1/2 w-1/3 -skew-x-12 bg-gradient-to-r from-transparent via-lime/40 to-transparent opacity-0" />
        </div>
      </div>
      {/* base */}
      <div aria-hidden className="relative -mx-[7%] h-3.5 rounded-b-2xl bg-gradient-to-b from-[#c9cbe0] to-[#8e91b3] shadow-[0_20px_40px_-12px_rgb(0_0_0/0.6)]">
        <span className="absolute left-1/2 top-0 h-1.5 w-1/5 -translate-x-1/2 rounded-b-lg bg-[#7a7d9e]" />
      </div>

      {/* notes that spring out on the result step (part of the image's label above) */}
      <AnimatePresence>
        {step === 2 && <>
          <Note key="lvl" className="-left-3 top-[18%] sm:-left-10" d={0}><LevelBadge level={S3.level} className="size-8 rounded-xl text-base" /><span>เสียงเติม</span></Note>
          <Note key="ev" className="-right-2 top-[44%] sm:-right-12" d={0.12}><span className="grid size-6 place-items-center rounded-full bg-brand text-white"><Play aria-hidden className="size-3 fill-current" /></span>หลักฐาน {fmtDuration(S3.evidence[0].start_s)}</Note>
          <Note key="none" className="bottom-[16%] left-[6%] sm:-left-6" d={0.24} lime>ไม่มีคะแนนรวม</Note>
        </>}
      </AnimatePresence>
    </div>

    {/* P'Pre peeks from behind the right edge, facing the screen */}
    <div aria-hidden className="pointer-events-none absolute -right-1 bottom-[30%] z-[-1] -scale-x-100 sm:-right-10 lg:-right-14">
      <PPre pose={s.pose} size={110} color="white" />
    </div>

    <div role="group" aria-label="ขั้นตอนในภาพตัวอย่าง" className="mt-6 flex items-center justify-center gap-1.5 sm:gap-2">
      {STEPS.map((x, i) => <span key={x.key} className="flex items-center gap-1.5 sm:gap-2">
        {i > 0 && <span aria-hidden className={cn("h-px w-4 sm:w-8", i <= step ? "bg-lime" : "bg-white/25")} />}
        <button type="button" aria-pressed={step === i} onClick={() => onPick(i)}
          className={cn("inline-flex min-h-10 items-center gap-1.5 rounded-full px-3.5 text-sm font-semibold transition-colors",
            step === i ? "bg-lime text-navy" : "bg-white/10 text-white/75 hover:bg-white/20")}>
          <x.Icon className={cn("size-4", step === i && i === 1 && !still && "animate-spin")} />{x.label}
        </button>
      </span>)}
    </div>
  </div>;
}

function Note({ children, className, d, lime }: { children: React.ReactNode; className?: string; d: number; lime?: boolean }) {
  const still = useReducedMotion();
  return <motion.span aria-hidden className={cn("absolute z-10 inline-flex items-center gap-2 rounded-2xl px-3 py-2 text-sm font-semibold shadow-lift",
    lime ? "bg-lime text-navy" : "bg-white text-ink", className)}
    initial={still ? false : { opacity: 0, scale: 0.5, y: 14 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={still ? undefined : { opacity: 0, scale: 0.6 }}
    transition={{ type: "spring", stiffness: 320, damping: 18, delay: d }}>{children}</motion.span>;
}
