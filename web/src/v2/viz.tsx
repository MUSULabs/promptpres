import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { roveKeys } from "./states";
import { animate, motion, useInView, useReducedMotion } from "motion/react";
import { ArrowDown, ArrowUp, Check, Equal, Flag, HelpCircle, Trophy, Wrench, type LucideIcon } from "lucide-react";
import type { Criterion, CriterionCode, Topic } from "@/contract";
import { COVERAGE_LABEL, fmtClock, fmtDuration } from "@/presentation";
import { cn, SHORT_NAME } from "./ui";

/** What each level looks like and says (owner's palette, 30 Nov 2026; see the level tokens in theme.css).
    Colour never stands alone: every use shows the number and, where there is room, the word and the icon.
    `on` = text colour on the solid fill. These are measured levels, not pass/fail, and never summed. */
export interface LevelTone { solid: string; soft: string; ink: string; on: string; word: string; Icon: LucideIcon }
export const LEVEL_TONE: Record<1 | 2 | 3 | 4, LevelTone> = {
  1: { solid: "var(--color-level-1)", soft: "var(--color-level-1-soft)", ink: "var(--color-level-1-ink)", on: "var(--color-ink)", word: "ดูก่อน", Icon: Flag },
  2: { solid: "var(--color-level-2)", soft: "var(--color-level-2-soft)", ink: "var(--color-level-2-ink)", on: "var(--color-ink)", word: "ควรปรับ", Icon: Wrench },
  3: { solid: "var(--color-level-3)", soft: "var(--color-level-3-soft)", ink: "var(--color-level-3-ink)", on: "#ffffff", word: "ใช้ได้", Icon: Check },
  4: { solid: "var(--color-level-4)", soft: "var(--color-level-4-soft)", ink: "var(--color-level-4-ink)", on: "var(--color-ink)", word: "จุดแข็ง", Icon: Trophy },
};
/** The tone of a level 1–4 (anything else, e.g. unanalysable, has none). */
export const levelTone = (level: number | null | undefined): LevelTone | null =>
  level === 1 || level === 2 || level === 3 || level === 4 ? LEVEL_TONE[level] : null;
/** Kept for older callers: the solid fill per level (index 1–4). */
export const LEVEL_COLOR = ["", LEVEL_TONE[1].solid, LEVEL_TONE[2].solid, LEVEL_TONE[3].solid, LEVEL_TONE[4].solid];

/** The level word with its icon, in the level's soft tint and ink (e.g. "จุดแข็ง" with a trophy). */
export function LevelWord({ level, className }: { level: number | null; className?: string }) {
  const t = levelTone(level);
  if (!t) return null;
  return <span data-level-word={level} className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold", className)}
    style={{ background: t.soft, color: t.ink }}><t.Icon aria-hidden className="size-3" />{t.word}</span>;
}

/* ---------- Levels ---------- */

/** 4-step level band. Unanalysable is a dashed outline with "?" — never an empty bar that could read as level 1. */
export function LevelMeter({ level, className, size = "md", dark }: { level: number | null; className?: string; size?: "sm" | "md"; dark?: boolean }) {
  const h = size === "sm" ? "h-1.5" : "h-2.5";
  if (level == null) return <div className={cn("flex items-center gap-1.5 text-xs font-semibold", dark ? "text-white/60" : "text-faint", className)}>
    <div className={cn("flex-1 rounded-full border-[1.5px] border-dashed", dark ? "border-white/40" : "border-faint", h)} /><HelpCircle className="size-4" />
  </div>;
  return <div className={cn("flex gap-1", className)} role="img" aria-label={`ระดับ ${level} จาก 4`}>
    {[1, 2, 3, 4].map((i) => <motion.div key={i} className={cn("flex-1 rounded-full", h)}
      initial={{ scaleX: 0.3, opacity: 0.4 }} whileInView={{ scaleX: 1, opacity: 1 }} viewport={{ once: true }}
      transition={{ delay: i * 0.08, duration: 0.5, ease: "easeOut" }}
      style={{ background: i <= level ? LEVEL_COLOR[level] : dark ? "rgb(255 255 255 / 0.15)" : "var(--color-line)", originX: 0 }} />)}
  </div>;
}

export function LevelBadge({ level, className, big }: { level: number | null; className?: string; big?: boolean }) {
  const s = big ? "size-14 text-2xl" : "size-10 text-lg";
  if (level == null) return <span role="img" aria-label="วิเคราะห์ไม่ได้" className={cn("grid shrink-0 place-items-center rounded-2xl border-[1.5px] border-dashed border-faint bg-white text-faint", s, className)} title="วิเคราะห์ไม่ได้" data-badge="na">
    <HelpCircle aria-hidden className={big ? "size-7" : "size-5"} />
  </span>;
  const t = levelTone(level);
  return <span role="img" className={cn("grid shrink-0 place-items-center rounded-2xl font-bold tabular-nums", s, className)}
    style={{ background: t?.solid, color: t?.on }} aria-label={`ระดับ ${level}${t ? ` ${t.word}` : ""}`} data-badge={level}>{level}</span>;
}

/** The level colour as a short tab hanging from the card edge, lined up with the level badge: from the top edge
 *  (side "top", a criterion card) or the left edge (side "left", a row under "ควรปรับก่อน"). It springs out of the edge
 *  once when it scrolls into view and reaches a little further while its card is hovered (`group/tab`) or open.
 *  With reduced motion it is simply there. Decoration only: the badge, word and icon carry the level. */
export function LevelTab({ level, side = "top", active, className }: { level: number | null | undefined; side?: "top" | "left"; active?: boolean; className?: string }) {
  const still = useReducedMotion();
  const tone = levelTone(level);
  if (!tone) return null;
  const top = side === "top";
  const pop = top ? { scaleY: [0, 2.4, 0.8, 1] } : { scaleX: [0, 2.4, 0.8, 1] };
  return <motion.span aria-hidden data-stripe={side} data-active={active || undefined}
    className={cn("pointer-events-none absolute z-10 transition-[height,width] duration-300 ease-out",
      top ? "top-0 h-1 origin-top rounded-b-full group-hover/tab:h-2 data-[active]:h-2"
        : "left-0 w-1 origin-left rounded-r-full group-hover/tab:w-2 data-[active]:w-2",
      level === 4 && (top ? "bg-level-4-gradient" : "bg-[linear-gradient(180deg,#22c55e,#d4f53c)]"), className)}
    style={level === 4 ? undefined : { background: tone.solid }}
    initial={still ? false : top ? { scaleY: 0 } : { scaleX: 0 }}
    whileInView={still ? undefined : pop}
    viewport={{ once: true, amount: 1 }}
    transition={{ duration: 0.55, times: [0, 0.45, 0.75, 1], ease: "easeOut", delay: 0.15 }} />;
}

/** A small level square for tables (history, compare). Unanalysable is a dashed "?" and is named so. */
export function LevelCell({ v, className }: { v: number | null; className?: string }) {
  return <span role="img" aria-label={v == null ? "วิเคราะห์ไม่ได้" : `ระดับ ${v}`}
    className={cn("grid place-items-center rounded-lg text-xs font-bold tabular-nums", v == null && "border-[1.5px] border-dashed border-faint text-faint", className)}
    style={v != null ? { background: levelTone(v)?.solid, color: levelTone(v)?.on } : undefined}>{v ?? "?"}</span>;
}

export function DeltaTag({ before, now, className }: { before: number | null | undefined; now: number | null; className?: string }) {
  if (before == null || now == null) return null;
  const d = now > before ? "up" : now < before ? "down" : "same";
  const cfg = {
    // down is orange, a signal to go and look, never the coral "look first" level or a verdict
    up: { Icon: ArrowUp, text: "ดีขึ้นจากรอบก่อน", cls: "bg-level-4-soft text-level-4-ink" },
    same: { Icon: Equal, text: "คงที่", cls: "bg-brand-50 text-brand" },
    down: { Icon: ArrowDown, text: "ลดลงจากรอบก่อน", cls: "bg-level-2-soft text-level-2-ink" },
  }[d];
  return <span data-delta={d} title={`ระดับรอบก่อน ${before} · รอบนี้ ${now}`} className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold", cfg.cls, className)}>
    <cfg.Icon className="size-3" />{cfg.text}
  </span>;
}

/* ---------- Numbers ---------- */

export function CountUp({ to, decimals = 0, duration = 1.2, className, suffix }: { to: number; decimals?: number; duration?: number; className?: string; suffix?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true });
  const still = useReducedMotion();
  const [v, setV] = useState(still ? to : 0);
  useEffect(() => {
    if (!inView || still) { if (still) setV(to); return; }
    const c = animate(0, to, { duration, ease: "easeOut", onUpdate: setV });
    return () => c.stop();
  }, [inView, to, duration, still]);
  return <span ref={ref} className={cn("tabular-nums", className)}>{v.toFixed(decimals)}{suffix}</span>;
}

/* ---------- Radar ---------- */

const ORDER: CriterionCode[] = ["C1", "C2", "S1", "S2", "S3", "N1", "N2", "T1"];

/** 8 axes, levels 1–4 (no total). Unanalysable = hollow dashed dot outside the scale. Optional dashed previous round.
 *  `dark` draws it for a blue/navy card (white grid, lime shape). */
export function Radar({ criteria, previous, size = 320, showLabels = true, className, active, onPick, dark }: {
  criteria: Criterion[]; previous?: Partial<Record<CriterionCode, number | null>>; size?: number; showLabels?: boolean;
  className?: string; active?: CriterionCode | null; onPick?: (c: CriterionCode) => void; dark?: boolean;
}) {
  const ref = useRef<SVGSVGElement>(null);
  const inView = useInView(ref, { once: true, margin: "-40px" });
  const still = useReducedMotion();
  const c = 160, R = 108;
  const pt = (i: number, r: number) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / ORDER.length;
    return [c + Math.cos(a) * r, c + Math.sin(a) * r] as const;
  };
  const byCode = Object.fromEntries(criteria.map((x) => [x.code, x])) as Record<CriterionCode, Criterion | undefined>;
  // an unanalysable axis is skipped (the shape joins its neighbours), so it never reads as level 0 or 1
  const poly = (lv: (code: CriterionCode) => number | null | undefined) =>
    ORDER.flatMap((code, i) => { const l = lv(code); return l == null ? [] : [pt(i, (l / 4) * R).join(",")]; }).join(" ");
  const now = poly((code) => byCode[code]?.level);
  const prev = previous ? poly((code) => previous[code]) : null;
  const grid = dark ? "white" : "var(--color-brand)";
  const shape = dark ? "var(--color-lime)" : "var(--color-brand)";

  return <svg ref={ref} viewBox={showLabels ? "-74 -14 468 348" : "36 36 248 248"} width={size} height={showLabels ? size * 348 / 468 : size}
    className={cn("h-auto max-w-full", className)} role="img"
    aria-label={"กราฟเรดาร์ 8 เกณฑ์: " + ORDER.map((code) => `${SHORT_NAME[code]} ${byCode[code]?.level ?? "วิเคราะห์ไม่ได้"}`).join(", ")}>
    {[1, 2, 3, 4].map((l) => <polygon key={l} points={ORDER.map((_, i) => pt(i, (l / 4) * R).join(",")).join(" ")}
      fill={l === 4 ? (dark ? "rgb(255 255 255 / 0.06)" : "var(--color-brand-50)") : "none"} stroke={grid} strokeOpacity={l === 4 ? 0.25 : 0.12} strokeWidth={1.2} />)}
    {ORDER.map((code, i) => { const [x, y] = pt(i, R); return <line key={code} x1={c} y1={c} x2={x} y2={y} stroke={grid} strokeOpacity={0.12} strokeWidth={1.2} />; })}
    {prev && <polygon points={prev} fill="none" stroke={dark ? "white" : "var(--color-faint)"} strokeOpacity={dark ? 0.55 : 1} strokeWidth={1.8} strokeDasharray="5 5" />}
    <motion.polygon data-shape="now" points={now} fill={shape} fillOpacity={dark ? 0.3 : 0.16} stroke={shape} strokeWidth={2.5} strokeLinejoin="round"
      initial={still ? false : { scale: 0, opacity: 0 }} animate={inView ? { scale: 1, opacity: 1 } : undefined}
      transition={{ type: "spring", stiffness: 110, damping: 18, delay: 0.15 }} style={{ transformOrigin: "160px 160px", transformBox: "view-box" }} />
    {ORDER.map((code, i) => {
      const cr = byCode[code]; const lv = cr?.level ?? null;
      const [x, y] = lv == null ? pt(i, R + 16) : pt(i, (lv / 4) * R);
      const [lx, ly] = pt(i, R + 38);
      const isActive = active === code;
      // each dot takes its level colour (number beside the name too), unanalysable stays a hollow dashed dot
      const dotFill = lv == null ? (dark ? "transparent" : "white") : LEVEL_COLOR[lv] ?? shape;
      return <g key={code} data-axis={code} data-level={lv ?? "unanalyzable"} className={onPick ? "cursor-pointer" : undefined} onClick={onPick ? () => onPick(code) : undefined}>
        {isActive && <circle cx={x} cy={y} r={15} fill={shape} fillOpacity={0.2} />}
        <motion.circle cx={x} cy={y} r={isActive ? 8 : 5.5} fill={dotFill}
          stroke={lv == null ? (dark ? "white" : "var(--color-faint)") : isActive ? (dark ? "white" : "var(--color-navy)") : "white"} strokeWidth={lv == null ? 1.8 : isActive ? 3 : 2}
          strokeDasharray={lv == null ? "3 3" : undefined}
          initial={still ? false : { scale: 0 }} animate={inView ? { scale: 1 } : undefined}
          transition={{ delay: 0.45 + i * 0.06, type: "spring", stiffness: 380, damping: 18 }} style={{ transformBox: "fill-box", transformOrigin: "center" }} />
        {showLabels && <text x={lx} y={ly} textAnchor={Math.abs(lx - c) < 8 ? "middle" : lx > c ? "start" : "end"} dominantBaseline="middle"
          className={cn("text-[13px] font-semibold", dark ? "fill-white" : "fill-ink", isActive && (dark ? "fill-lime" : "fill-brand"))}>
          {SHORT_NAME[code]}<tspan className={dark ? "fill-white/60 font-normal" : "fill-faint font-normal"}> {lv ?? "?"}</tspan>
        </text>}
      </g>;
    })}
  </svg>;
}

/* ---------- Trend lines (home page) ---------- */

type TrendRun = { key: string; label: string; levels: Partial<Record<CriterionCode, number | null>> };

/** Levels 1–4 of each criterion across rounds (oldest left). The picked criterion is drawn strong with dots; a round
    that could not analyse it breaks the line (never a drop to a low level). Plain SVG, no chart library, no motion. */
export function TrendLines({ runs, pick }: { runs: TrendRun[]; pick: CriterionCode | null }) {
  const n = runs.length;
  const x = (i: number) => ((i + 0.5) / Math.max(1, n)) * 100;
  const y = (level: number) => ((4 - level) / 3) * 100;
  // one polyline per unbroken stretch of levels
  const segments = (code: CriterionCode) => {
    const out: string[][] = [[]];
    runs.forEach((r, i) => { const v = r.levels[code]; if (v == null) out.push([]); else out[out.length - 1].push(`${x(i)},${y(v)}`); });
    return out.filter((s) => s.length > 0);
  };
  const said = pick ? ` · ${SHORT_NAME[pick]}: ` + runs.map((r) => `${r.label} ${r.levels[pick] == null ? "วิเคราะห์ไม่ได้" : `ระดับ ${r.levels[pick]}`}`).join(", ") : "";
  return <div role="img" aria-label={`กราฟเส้นระดับรายเกณฑ์ ${n} รอบล่าสุด${said}`} className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-2">
    <div aria-hidden className="relative h-64 text-[11px] text-faint">
      {[4, 3, 2, 1].map((l) => <span key={l} className="absolute right-0 -translate-y-1/2 tabular-nums" style={{ top: `calc(0.5rem + (100% - 1rem) * ${y(l) / 100})` }}>{l}</span>)}
    </div>
    <div className="relative h-64">
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-x-0 top-2 h-[calc(100%-1rem)] w-full overflow-visible" aria-hidden>
        {[1, 2, 3, 4].map((l) => <line key={l} x1="0" x2="100" y1={y(l)} y2={y(l)} stroke="var(--color-line)" strokeDasharray="3 6" vectorEffect="non-scaling-stroke" />)}
        {ORDER.filter((c) => c !== pick).map((c) => segments(c).map((s, k) => <polyline key={`${c}-${k}`} points={s.join(" ")} fill="none" stroke="var(--color-brand-200)"
          strokeWidth={1.5} strokeOpacity={pick ? 0.35 : 1} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />))}
        {pick && segments(pick).map((s, k) => <polyline key={`p-${k}`} points={s.join(" ")} fill="none" stroke="var(--color-brand)" strokeWidth={3} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />)}
      </svg>
      {pick && runs.map((r, i) => { const v = r.levels[pick]; if (v == null) return null;
        return <span key={r.key} data-trend-dot={pick} data-session={r.key} title={`${r.label}: ระดับ ${v}`}
          className="absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-brand ring-2 ring-white"
          style={{ left: `${x(i)}%`, top: `calc(0.5rem + (100% - 1rem) * ${y(v) / 100})` }} />; })}
    </div>
    <div aria-hidden className="col-start-2 mt-1.5 grid text-center text-[11px] text-faint" style={{ gridTemplateColumns: `repeat(${Math.max(1, n)}, minmax(0, 1fr))` }}>
      {runs.map((r, i) => <span key={r.key} className={cn("truncate px-0.5", n > 4 && i % 2 === 1 && "max-sm:invisible")}>{r.label}</span>)}
    </div>
  </div>;
}

/* ---------- Per-criterion mini charts ---------- */

/** T1: deviation from the target on a −30%…+30% arc. The level-4/3 zones come from config (`bands`, via
    /api/criteria) and are drawn as soft bands; without them only the needle shows. */
export function TimeGauge({ span, target, bands, className }: { span: number; target: number; bands?: { l4: number; l3: number } | null; className?: string }) {
  const dev = ((span - target) / target) * 100;
  const clamp = Math.max(-30, Math.min(30, dev));
  const angle = (clamp / 30) * 90; // −90 … 90
  const deg = (pct: number) => Math.min(90, (pct / 30) * 90);
  const p = (a: number, r = 80) => [100 + r * Math.sin((a * Math.PI) / 180), 100 - r * Math.cos((a * Math.PI) / 180)] as const;
  const arc = (from: number, to: number) => { const [x1, y1] = p(from), [x2, y2] = p(to); return `M${x1} ${y1} A80 80 0 0 1 ${x2} ${y2}`; };
  // the needle turns with an SVG rotate around the hub (a CSS rotate on an SVG group pivots on the wrong point)
  const ref = useRef<SVGSVGElement>(null);
  const seen = useInView(ref, { once: true });
  const still = useReducedMotion();
  const [a, setA] = useState(still ? angle : -90);
  useEffect(() => {
    if (still) { setA(angle); return; }
    if (!seen) return;
    const c = animate(-90, angle, { type: "spring", stiffness: 60, damping: 12, delay: 0.2, onUpdate: setA });
    return () => c.stop();
  }, [seen, still, angle]);
  const [tx1, ty1] = p(0, 66), [tx2, ty2] = p(0, 93);
  return <div className={cn("relative", className)}>
    <svg ref={ref} viewBox="0 -8 200 128" className="w-full overflow-visible" role="img"
      aria-label={`เวลานำเสนอจริง ${fmtDuration(span)} เป้าหมาย ${fmtDuration(target)} ${dev >= 0 ? "ยาวกว่า" : "สั้นกว่า"}เป้าหมาย ${Math.abs(dev).toFixed(1)}%`}>
      <path d={arc(-90, 90)} fill="none" stroke="var(--color-brand-50)" strokeWidth={16} />
      {bands && <path d={arc(-deg(bands.l3), deg(bands.l3))} fill="none" stroke="color-mix(in srgb, var(--color-level-3) 32%, white)" strokeWidth={16} data-band="3" />}
      {bands && <path d={arc(-deg(bands.l4), deg(bands.l4))} fill="none" stroke="var(--color-level-4)" strokeWidth={16} data-band="4" />}
      <line x1={tx1} y1={ty1} x2={tx2} y2={ty2} stroke="var(--color-navy)" strokeWidth={2} strokeLinecap="round" />
      <text x={100} y={-1} className="fill-ink text-[10px] font-semibold" textAnchor="middle">เป้าหมาย {fmtDuration(target)}</text>
      <g transform={`rotate(${a} 100 100)`} data-angle={Math.round(angle)} data-drawn={Math.round(a)}>
        <line x1={100} y1={100} x2={100} y2={36} stroke="var(--color-navy)" strokeWidth={4} strokeLinecap="round" />
      </g>
      <circle cx={100} cy={100} r={7} fill="var(--color-navy)" />
      <circle cx={100} cy={100} r={2.5} fill="white" />
      <text x={20} y={117} className="fill-muted text-[10px]" textAnchor="middle">สั้นไป</text>
      <text x={180} y={117} className="fill-muted text-[10px]" textAnchor="middle">ยาวไป</text>
    </svg>
    <p className="mt-1 text-center text-sm"><b className="text-lg tabular-nums">{fmtDuration(span)}</b> <span className="text-muted tabular-nums">({dev >= 0 ? "+" : ""}{dev.toFixed(1)}%)</span></p>
    {/* the zones are level colours, so they carry their level words too (never colour alone) */}
    {bands && <p className="mt-1.5 flex flex-wrap justify-center gap-x-3 gap-y-1 text-[11px] text-muted" data-gauge-legend>
      <span className="flex items-center gap-1"><span className="h-2 w-3 rounded-sm" style={{ background: "var(--color-level-4)" }} />ระดับ 4 {LEVEL_TONE[4].word}</span>
      <span className="flex items-center gap-1"><span className="h-2 w-3 rounded-sm" style={{ background: "color-mix(in srgb, var(--color-level-3) 32%, white)" }} />ระดับ 3 {LEVEL_TONE[3].word}</span>
    </p>}
  </div>;
}

/** S1: speaking rate on a 2–8 syllables/s ruler with the rubric band highlighted. */
export function SpeedRuler({ value, band, className }: { value: number; band: [number, number]; className?: string }) {
  const min = 2, max = 8, pct = (v: number) => ((Math.max(min, Math.min(max, v)) - min) / (max - min)) * 100;
  return <div className={cn("pt-8", className)}>
    <div className="relative h-3 rounded-full bg-brand-50">
      <div className="absolute inset-y-0 rounded-full bg-lime" style={{ left: `${pct(band[0])}%`, width: `${pct(band[1]) - pct(band[0])}%` }} />
      <motion.div className="absolute -top-8 flex -translate-x-1/2 flex-col items-center" initial={{ left: "0%" }} whileInView={{ left: `${pct(value)}%` }}
        viewport={{ once: true }} transition={{ type: "spring", stiffness: 70, damping: 14 }}>
        <span className="rounded-md bg-navy px-1.5 py-0.5 text-[11px] font-bold text-white tabular-nums">{value.toFixed(1)}</span>
        <span className="h-6 w-0.5 rounded-full bg-navy" />
      </motion.div>
    </div>
    <div className="mt-1.5 flex justify-between text-[11px] text-faint"><span>ช้า</span><span className="flex items-center gap-1"><span className="h-2 w-4 rounded-full bg-lime" />ช่วงที่ฟังสบาย (พยางค์/วินาที)</span><span>เร็ว</span></div>
  </div>;
}

/** C2: topic coverage donut (clear / brief / not mentioned). */
export function CoverageDonut({ topics, size = 124, className }: { topics: Topic[]; size?: number; className?: string }) {
  const still = useReducedMotion();      // MotionConfig "user" skips transforms only, not strokeDashoffset
  const n = topics.length || 1;
  const parts = [
    { k: "clear", label: COVERAGE_LABEL.clear, color: "var(--color-brand)", v: topics.filter((t) => t.coverage === "clear").length },
    { k: "brief", label: COVERAGE_LABEL.brief, color: "var(--color-brand-300)", v: topics.filter((t) => t.coverage === "brief").length },
    { k: "not_mentioned", label: COVERAGE_LABEL.not_mentioned, color: "var(--color-line)", v: topics.filter((t) => t.coverage === "not_mentioned").length },
  ];
  const r = 44, C = 2 * Math.PI * r;
  let acc = 0;
  return <div className={cn("flex items-center gap-4", className)}>
    <svg viewBox="0 0 120 120" width={size} height={size} className="-rotate-90 shrink-0">
      <circle cx={60} cy={60} r={r} fill="none" stroke="var(--color-brand-50)" strokeWidth={14} />
      {parts.map((p) => {
        const len = (p.v / n) * C; const off = acc; acc += len;
        return <motion.circle key={p.k} cx={60} cy={60} r={r} fill="none" stroke={p.color} strokeWidth={14}
          strokeDasharray={`${Math.max(0, len - 2)} ${C}`} initial={still ? false : { strokeDashoffset: C }} animate={still ? { strokeDashoffset: -off } : undefined}
          whileInView={still ? undefined : { strokeDashoffset: -off }} viewport={{ once: true }}
          transition={{ duration: 0.9, ease: "easeOut" }} />;
      })}
    </svg>
    <ul className="space-y-1.5 text-sm">
      {parts.map((p) => <li key={p.k} className="flex items-center gap-2">
        <span className="size-2.5 rounded-full" style={{ background: p.color }} /><span className="text-muted">{p.label}</span> <b className="tabular-nums">{p.v}</b>
      </li>)}
    </ul>
  </div>;
}

/** C1: planned order (left) vs order first explained (right). Crossing lines = swapped pairs.
 *  Like C1 itself (thresholds counted_labels), only topics explained clearly and found in the clip are compared;
 *  a line is marked swapped only when some other compared topic is in the opposite order, so a skipped topic in
 *  between never makes the rest look out of order. */
export function OrderFlow({ topics, className }: { topics: Topic[]; className?: string }) {
  const still = useReducedMotion();
  const planned = [...topics].sort((a, b) => a.order - b.order);
  const spoken = planned.filter((t) => t.coverage === "clear" && t.first_mention_s != null).sort((a, b) => a.first_mention_s! - b.first_mention_s!);
  const row = 26, h = planned.length * row + 6;
  const spokenIdx = new Map(spoken.map((t, i) => [t.id, i]));
  const crosses = (t: Topic) => spoken.some((o) => o.id !== t.id && Math.sign(o.order - t.order) !== Math.sign(o.first_mention_s! - t.first_mention_s!));
  // Columns may shrink below a long title (minmax 0), so a real topic list is cut with "…" instead of pushing the
  // picture out of the card. On a narrow card the spoken side shows topic numbers only, leaving the width to the plan.
  return <div className={cn("@container max-w-2xl", className)} data-order-flow><div className="grid grid-cols-[minmax(0,1fr)_56px_auto] items-start gap-1 text-[12px] @md:grid-cols-[minmax(0,1fr)_56px_minmax(0,1fr)]">
    <div className="min-w-0"><p className="mb-1 font-semibold text-faint">แผน</p>{planned.map((t) => <p key={t.id} className="truncate" title={t.title} style={{ height: row, lineHeight: `${row}px` }}>{t.order}. {t.title}</p>)}</div>
    <svg viewBox={`0 0 56 ${h}`} width={56} height={h} className="mt-[22px] overflow-visible">
      {planned.map((t, i) => {
        const j = spokenIdx.get(t.id); if (j == null) return null;
        const y1 = i * row + row / 2, y2 = j * row + row / 2, swapped = crosses(t);
        return <motion.path key={t.id} d={`M2 ${y1} C28 ${y1} 28 ${y2} 54 ${y2}`} fill="none" stroke={swapped ? "var(--color-navy)" : "var(--color-brand-300)"}
          strokeWidth={swapped ? 3 : 2} strokeDasharray={swapped ? "5 4" : undefined} data-order-line={t.id} data-swapped={swapped || undefined}
          initial={still ? false : { pathLength: 0 }} whileInView={still ? undefined : { pathLength: 1 }} viewport={{ once: true }} transition={{ duration: 0.7, delay: i * 0.1 }} />;
      })}
    </svg>
    <div className="min-w-0"><p className="mb-1 whitespace-nowrap font-semibold text-faint">พูดจริง</p>{spoken.map((t) => <p key={t.id} className="flex min-w-0 items-center" title={t.title} style={{ height: row }} data-spoken={t.order}>
        <span aria-hidden className="grid h-5 min-w-5 place-items-center rounded-full bg-brand-50 px-1.5 text-[11px] font-bold text-brand tabular-nums @md:hidden">{t.order}</span>
        <span className="sr-only @md:not-sr-only @md:block @md:min-w-0 @md:truncate">{t.order}. {t.title}</span></p>)}
      {planned.length > spoken.length && <p className="whitespace-nowrap text-faint @md:truncate" style={{ height: row, lineHeight: `${row}px` }} data-not-counted>ไม่นับ {planned.length - spoken.length} หัวข้อ</p>}</div>
  </div>
    {planned.length > spoken.length && <p className="mt-2 text-[11px] text-muted">เกณฑ์นี้ดูลำดับเฉพาะหัวข้อที่อธิบายชัดเจน หัวข้อที่พูดสั้น ๆ หรือไม่พูดถึงจึงไม่นับ</p>}
  </div>;
}

/** Share-of-time bar (N2 head direction, N1 hands visible/active). */
export function ShareBar({ parts, className }: { parts: { label: string; pct: number; color: string }[]; className?: string }) {
  return <div className={className}>
    <div className="flex h-3 gap-0.5 overflow-hidden rounded-full bg-brand-50">
      {parts.map((p, i) => <motion.div key={p.label} className="first:rounded-l-full last:rounded-r-full" style={{ background: p.color }}
        initial={{ width: 0 }} whileInView={{ width: `${p.pct}%` }} viewport={{ once: true }} transition={{ duration: 0.8, delay: i * 0.1 }} />)}
    </div>
    <ul className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs">
      {parts.map((p) => <li key={p.label} className="flex items-center gap-1.5"><span className="size-2.5 rounded-full" style={{ background: p.color }} /><span className="text-muted">{p.label}</span> <b className="tabular-nums">{Math.round(p.pct)}%</b></li>)}
    </ul>
  </div>;
}

/** Moments along the clip (S2 pauses, S3 fillers, N1 still spans) as marks on one strip. */
export function MomentStrip({ evidence, duration, color = "var(--color-brand)", className, onSeek }: {
  evidence: { start_s: number; end_s: number }[]; duration: number; color?: string; className?: string; onSeek?: (s: number) => void;
}) {
  const [at, setAt] = useState(0);
  const focusAt = Math.min(at, evidence.length - 1);
  // with a video: one Tab stop, arrow keys move between the marks
  return <div className={cn("relative h-6 rounded-lg bg-brand-50", className)}
    {...(onSeek && evidence.length ? { role: "toolbar", "aria-label": `หลักฐาน ${evidence.length} จุด ใช้ลูกศรซ้ายขวาเลือกจุด`, onKeyDown: (e: KeyboardEvent<HTMLElement>) => roveKeys(e, setAt) } : {})}>
    {evidence.map((e, i) => {
      const w = Math.max(0.9, ((e.end_s - e.start_s) / duration) * 100);
      const style = { left: `${(e.start_s / duration) * 100}%`, width: `${w}%`, background: color, minWidth: 4 };
      const anim = { initial: { scaleY: 0 }, whileInView: { scaleY: 1 }, viewport: { once: true }, transition: { delay: i * 0.03 } };
      // only clickable when there is a video to jump in; otherwise a plain mark, not a dead button
      return onSeek ? <motion.button key={i} type="button" data-rove tabIndex={i === focusAt ? 0 : -1} aria-label={`ไปที่ ${fmtClock(e.start_s)}`} onClick={() => { setAt(i); onSeek(e.start_s); }}
        className="absolute inset-y-1 rounded-sm hover:brightness-125 focus-visible:z-10" style={style} {...anim} />
        : <motion.span key={i} aria-hidden className="absolute inset-y-1 rounded-sm" style={style} {...anim} />;
    })}
  </div>;
}
