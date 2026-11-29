/* Sample app screens for the landing (made-up data from v2/sample.ts, labelled as a sample where they appear):
   recording, analysing and the result. The hero laptop and the "ใช้งาน 3 ขั้น" story both show them. */
import { motion, useReducedMotion } from "motion/react";
import { CheckCircle2 } from "lucide-react";
import { PPre } from "@/v2/PPre";
import { SHORT_NAME } from "@/v2/ui";
import { LevelMeter, Radar } from "@/v2/viz";
import { RESULT } from "@/v2/sample";

export function ScreenRecord() {
  return <div className="relative grid h-[85%] place-items-center overflow-hidden rounded-2xl bg-navy">
    <div className="absolute inset-6 rounded-xl border border-dashed border-white/30" />
    <PPre pose="point" size={140} color="white" className="translate-y-6" />
    <span className="absolute left-4 top-3 flex items-center gap-1.5 rounded-full bg-white/15 px-2.5 py-0.5 text-xs font-bold text-white"><motion.span className="size-2 rounded-full bg-lime" animate={{ opacity: [1, 0.2, 1] }} transition={{ duration: 1, repeat: Infinity }} />กำลังอัด 03:12</span>
    <div className="absolute bottom-3 left-4 flex items-end gap-1">{Array.from({ length: 14 }).map((_, i) => <motion.span key={i} className="w-1 rounded-full bg-lime" animate={{ height: [5, 7 + ((i * 7) % 20), 5] }} transition={{ duration: 0.6 + (i % 4) * 0.15, repeat: Infinity }} />)}</div>
    <div className="absolute right-3 top-3 space-y-1 text-[11px] text-white">{["แสงพอ", "ได้ยินเสียง", "เห็นมือ"].map((x) => <p key={x} className="flex items-center gap-1 rounded-full bg-white/10 px-2"><CheckCircle2 className="size-3 text-lime" />{x}</p>)}</div>
  </div>;
}

/** The waiting step: P'Pre thinks while the 4 skills are worked through one after another. */
export function ScreenAnalyse() {
  const still = useReducedMotion();
  const skills = ["เนื้อหา", "การพูด", "ภาษากาย", "เวลา"];
  return <div className="grid h-[85%] grid-cols-[auto_1fr] items-center gap-5 rounded-2xl bg-surface px-5">
    <PPre pose="think" size={120} />
    <div>
      <p className="text-sm font-bold">กำลังวิเคราะห์ 8 เกณฑ์</p>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-brand-100">
        <motion.div className="h-full rounded-full bg-brand" initial={{ width: still ? "70%" : "8%" }} animate={{ width: "70%" }} transition={{ duration: 2.4, ease: "easeOut" }} />
      </div>
      <ul className="mt-3 space-y-1.5 text-xs">
        {skills.map((s, i) => <motion.li key={s} className="flex items-center gap-2" initial={still ? false : { opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.2 + i * 0.35 }}>
          <CheckCircle2 className={i < 3 ? "size-3.5 text-brand" : "size-3.5 text-faint"} />{s}{i === 3 && <span className="text-faint">…</span>}
        </motion.li>)}
      </ul>
    </div>
  </div>;
}

export function ScreenResult() {
  return <div className="grid h-[85%] grid-cols-[1fr_1.1fr] items-center gap-3">
    <Radar criteria={RESULT.criteria} size={200} showLabels={false} />
    <div className="space-y-2">{RESULT.criteria.slice(2, 7).map((c) => <div key={c.code} className="rounded-lg bg-surface px-2.5 py-1.5">
      <p className="mb-1 flex justify-between text-xs font-semibold">{SHORT_NAME[c.code]}<span className="text-muted">{c.level ?? "?"}</span></p><LevelMeter level={c.level} size="sm" /></div>)}</div>
  </div>;
}
