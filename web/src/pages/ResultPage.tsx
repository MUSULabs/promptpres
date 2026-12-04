/* /sessions/:id: the result of one round (useSessionResult asks every 4 s until it is done).
   Before it is done: waiting / failed / not sent views. When done: a reveal (first time this round is opened,
   skippable), the stage-lights moment if this round lit this week's light, then three steps (owner, 30 Nov 2026,
   after feed up / feed back / feed forward): 1 the goal (planned topics, target time), 2 what you got (radar and
   the 8 levels by skill, compared with the last round), 3 where to next (the first thing to fix as a spotlight,
   the strengths, the coach's plan). Then the 8 cards grouped by skill and the evidence room (video, timeline,
   transcript).
   Level colours (owner, 30 Nov 2026): 4 จุดแข็ง green · 3 ใช้ได้ blue · 2 ควรปรับ orange · 1 ดูก่อน coral, always with
   the number, the word and an icon (LEVEL_TONE in v2/viz.tsx). Unanalysable is a dashed grey "?", never a level.
   Badges ↑ = ↓ compare with the previous finished round of a comparable rubric only (trend.ts previousRun). */
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AnimatePresence, motion, useInView, useIsPresent, useReducedMotion } from "motion/react";
import confetti from "canvas-confetti";
import { Link, useParams } from "react-router-dom";
import {
  ArrowDown, ArrowLeftRight, ArrowRight, ArrowUp, Check, ChevronDown, ChevronRight, Clapperboard, Clock3, Crosshair, Equal, Flag, HelpCircle, Info, Lightbulb, ListChecks, ListOrdered, Mic, Minus, Pause, Play, RefreshCw, Target, Trophy, Undo2, VideoOff, Zap, type LucideIcon,
} from "lucide-react";
import { api } from "@/api";
import type { CriteriaMeta, Criterion, CriterionCode, CriterionMeta, Result, SessionRow, Topic, TranscriptItem } from "@/contract";
import { COVERAGE_LABEL, CRITERION_NAME, SKILLS, TERM, VALUE_LABEL, fmtClock, fmtDuration, fmtTime, splitClocks } from "@/presentation";
import { MIXED_RUBRIC_NOTE, finishedRuns, previousRun } from "@/trend";
import { useSessionResult } from "@/useSessionResult";
import { Button, SectionTitle, SHORT_NAME, SKILL_STYLE, SkillIcon, cn } from "@/v2/ui";
import { Shell } from "@/v2/Shell";
import { PPre } from "@/v2/PPre";
import { CountUp, CoverageDonut, DeltaTag, LEVEL_TONE, LevelBadge, LevelMeter, LevelTab, LevelWord, MomentStrip, OrderFlow, Radar, ShareBar, SpeedRuler, TimeGauge, levelTone } from "@/v2/viz";
import { StageLights } from "@/v2/StageLights";
import { EmptyState, ErrorPanel, HelpTip, Skeleton, SkipButton, roveKeys, useFocusTrap } from "@/v2/states";
import { PREF, readPref, useMissions, writePref } from "@/v2/prefs";
import { MAX_LIGHTS, firstOfItsWeek, stageLights, weekIndex, type StageState } from "@/v2/streak";
import { rehearsals, useSessions } from "@/v2/sessions";
import { PATH } from "@/v2/paths";
import { thDate } from "@/v2/time";
import { t1Bands } from "@/v2/criteriaMeta";
import { FailedView, NotSentView, WaitingView } from "./Waiting";

/** Jump the video to a time. null = no playable video: times are shown as text, not buttons. */
type Seek = ((s: number) => void) | null;
type Levels = Partial<Record<CriterionCode, number | null>>;

/* What the parts of the page share: config texts from the API, the previous round for the badges. */
interface Ctx {
  meta: CriteriaMeta; fb: Record<string, string>; metaStatus: "loading" | "ready" | "failed"; retryMeta: () => void;
  prev: Levels | undefined; prevRow: SessionRow | null;
  /** why there is (or is not) a previous round to compare with */ prevState: PrevState;
}
type PrevState = "loading" | "failed" | "first" | "other-rubric" | "ok";
const R = createContext<Ctx>({ meta: {}, fb: {}, metaStatus: "loading", retryMeta: () => {}, prev: undefined, prevRow: null, prevState: "loading" });
const useR = () => useContext(R);

/** Short reading of a card: the interpret word for its level, plus slow/fast (range) or over/under (sign). */
function readCard(c: Criterion, meta?: CriterionMeta): { word: string; detail?: string } | null {
  const interpret = meta?.interpret;
  if (!interpret || c.status !== "ok" || c.level == null) return null;
  const word = interpret.levels[String(c.level)] ?? "";
  let detail: string | undefined;
  const key = meta?.scored_values[0];
  const band = key ? meta?.levels?.["4"]?.[key] : undefined;
  const value = key ? c.values[key] : null;
  if (interpret.range && Array.isArray(band) && value != null) {
    const [low, high] = band as [number, number];
    detail = value < low ? interpret.range.below : value > high ? interpret.range.above : interpret.range.within;
  }
  const signed = interpret.sign ? c.values[interpret.sign.key] : null;
  if (interpret.sign && signed != null && signed !== 0) detail = signed > 0 ? interpret.sign.above : interpret.sign.below;
  return { word, detail };
}

/** The one-line reading of a card as text ("word · detail"), or the plain level when the config texts are missing. */
function readLine(c: Criterion, meta?: CriterionMeta): string {
  const r = readCard(c, meta);
  return r ? [r.word, r.detail].filter(Boolean).join(" · ") : c.level != null ? `ระดับ ${c.level} จาก 4` : "";
}

export default function ResultPage() {
  const { id = "" } = useParams();
  return <ResultRoute key={id} id={id} />;
}

function ResultRoute({ id }: { id: string }) {
  const data = useSessionResult(id);
  const { res, err, retry, reconnecting, now } = data;
  // the waiting page says "you can close this": the tab title tells when the result is ready (or failed)
  const status = res?.status;
  useEffect(() => {
    if (status === "queued" || status === "processing") document.title = `${status === "queued" ? "รอคิววิเคราะห์" : "กำลังวิเคราะห์"} · PromptPre's`;
    else if (data.waited && (status === "done" || status === "failed")) document.title = `${status === "done" ? "ผลออกแล้ว" : "วิเคราะห์ไม่สำเร็จ"} · PromptPre's`;
  }, [status, data.waited]);
  const frame = (title: string, body: ReactNode) => <Shell page="result" title={title}>{body}</Shell>;
  if (err?.status === 404) return frame("ไม่พบรอบซ้อม", <EmptyState pose="think" face="worried" title="ไม่พบรอบซ้อมนี้" action={<Button asChild><Link to={PATH.history}>ไปที่ประวัติการซ้อม</Link></Button>}>ลิงก์อาจผิด หรือรอบนี้เป็นของบัญชีอื่น</EmptyState>);
  if (err?.status === 409) return <NotSentView id={id} />;
  if (err) return frame("ผลการซ้อม", <ErrorPanel what="โหลดผลไม่สำเร็จ" why={err.message} todo="ตรวจการเชื่อมต่อแล้วลองใหม่" actions={<Button size="sm" onClick={retry}><RefreshCw />ลองใหม่</Button>} />);
  if (!res) return frame("ผลการซ้อม", <div className="space-y-5" role="status" aria-label="กำลังโหลดผล">
    {reconnecting && <ErrorPanel tone="info" what="กำลังเชื่อมต่อใหม่…" todo="หน้านี้จะลองใหม่เอง" />}
    <Skeleton className="h-56 rounded-panel" /><Skeleton className="h-96 rounded-panel" /></div>);
  if (res.status === "queued" || res.status === "processing") return <WaitingView res={res} now={now} reconnecting={reconnecting} />;
  if (res.status === "failed") return <FailedView res={res} />;
  if (res.status !== "done") return <NotSentView id={id} />;
  return <ResultView result={res} data={data} />;
}

// rounds whose reveal already played, kept in this browser (not just this tab), so an old round never celebrates again
const seenList = () => (readPref(PREF.revealSeen) ?? "").split(",").filter(Boolean);
const seenReveal = (id: string) => seenList().includes(id);
const rememberReveal = (id: string) => writePref(PREF.revealSeen, [...seenList().filter((x) => x !== id), id].slice(-30).join(","));

function ResultView({ result, data }: { result: Result; data: ReturnType<typeof useSessionResult> }) {
  const { rows, error: listError, reload } = useSessions();
  const mine = useMemo(() => rehearsals(rows), [rows]);
  const prevRow = useMemo(() => previousRun(mine, result.session_id, result.versions.rubric), [mine, result]);
  // no previous round can mean: the list is still loading or failed, this is the first finished round, or every
  // earlier round used a rubric that cannot be compared with this one; each gets its own sentence
  const prevState: PrevState = prevRow ? "ok" : rows == null ? (listError ? "failed" : "loading")
    : finishedRuns(mine).findIndex((r) => r.session_id === result.session_id) > 0 ? "other-rubric" : "first";
  const ctx: Ctx = { meta: data.meta, fb: data.fb, metaStatus: data.metaStatus, retryMeta: data.retryMeta, prev: prevRow?.levels ?? undefined, prevRow, prevState };
  const stage = useMemo(() => stageLights(mine, new Date()), [mine]);
  // the stage-light moment belongs to the round that lit this week's light, not to an old round opened later
  const litThisRound = firstOfItsWeek(mine, result.session_id) && stage.practicedThisWeek
    && weekIndex(new Date(result.created_at)) === weekIndex(new Date());
  // The round list refreshes more slowly than this page: a round that has just finished may still be listed as
  // "processing", so the reveal would miss the previous round and this week's light. Ask once more, and start the
  // reveal when the list knows this round is done (or cannot be loaded).
  const listed = !!rows?.some((r) => r.session_id === result.session_id && r.status === "done");
  const [staleRows, setStaleRows] = useState<SessionRow[] | null | undefined>(undefined);
  useEffect(() => {
    if (rows && !listed && staleRows === undefined) { setStaleRows(rows); reload(); }
  }, [rows, listed, staleRows, reload]);
  const listReady = listed || listError != null || (rows !== null && staleRows !== undefined && rows !== staleRows);
  // "pending" waits for the round list. Then the reveal plays only for a round the user just waited for, or for
  // their newest finished round; an older round opened later shows the result straight away. Under reduced motion
  // the reveal is not played by itself (the stage-lights moment still is, it has its own skip and no motion).
  const still = useReducedMotion();
  const [phase, setPhase] = useState<"pending" | "reveal" | "stage" | "done">(() => (seenReveal(result.session_id) ? "done" : "pending"));
  const at = mine.find((r) => r.session_id === result.session_id)?.created_at ?? result.created_at;
  const newer = mine.some((r) => r.session_id !== result.session_id && r.status === "done" && r.created_at >= at);
  useLayoutEffect(() => {          // before paint, so the overlay never flashes in over a result already shown
    if (phase === "pending" && listReady) setPhase(newer && !data.waited ? "done" : still ? (litThisRound ? "stage" : "done") : "reveal");
  }, [phase, listReady, newer, data.waited, still, litThisRound]);
  useEffect(() => { if (phase === "reveal" || phase === "stage") rememberReveal(result.session_id); }, [phase, result.session_id]);
  // a round list that never answers must not keep the result hidden
  useEffect(() => { if (phase !== "pending") return; const t = window.setTimeout(() => setPhase("done"), 6_000); return () => window.clearTimeout(t); }, [phase]);
  const [active, setActive] = useState<CriterionCode | null>(null);
  const player = useVideo();
  const studio = useRef<HTMLDivElement>(null);
  // a time outside the evidence room jumps up to the video; "กลับไปที่เดิม" brings the user back to where they clicked
  const [back, setBack] = useState<{ y: number; el: HTMLElement | null } | null>(null);
  const studioSeen = useInView(studio, { amount: 0.1 });
  const seek: Seek = player.ready ? (s) => {
    const el = document.activeElement instanceof HTMLElement && document.activeElement !== document.body ? document.activeElement : null;
    setBack({ y: window.scrollY, el });
    player.seek(s);
    studio.current?.scrollIntoView({ block: "start" });   // no forced "smooth": the page CSS turns it off for reduced motion
  } : null;
  const goBack = () => {
    if (!back) return;
    if (back.el?.isConnected) { back.el.scrollIntoView({ block: "center" }); back.el.focus({ preventScroll: true }); }
    else window.scrollTo({ top: back.y });
    setBack(null);
  };
  const date = thDate(result.created_at, { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" });
  const pick = (c: CriterionCode) => {
    setActive(c);
    window.setTimeout(() => {
      const card = document.getElementById(`card-${c}`);
      card?.scrollIntoView({ block: "center" });
      (card?.querySelector<HTMLElement>("button[aria-expanded]") ?? card)?.focus({ preventScroll: true });   // keyboard lands on the card too
    }, 60);
  };

  return <R.Provider value={ctx}><Shell page="result" title="ผลการซ้อม" subtitle={`รอบวันที่ ${date}`}>
    <AnimatePresence>
      {phase === "reveal" && <Reveal key="r" result={result} onDone={() => setPhase(litThisRound ? "stage" : "done")} onSkip={() => setPhase("done")} />}
      {phase === "stage" && <StageMoment key="s" stage={stage} onDone={() => setPhase("done")} />}
    </AnimatePresence>

    {/* while it is still open whether the opening scene plays, the result stays hidden, so the scene never
        pops in over a page the user has started reading */}
    <div className={cn(phase === "pending" && "invisible")} aria-busy={phase === "pending" || undefined} data-result-body>
    <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
      <Button size="sm" variant="ghost" onClick={() => setPhase("reveal")}><RefreshCw />เล่นฉากเปิดผลอีกครั้ง</Button>
      {prevRow && <Button size="sm" variant="soft" asChild className="ml-auto"><Link to={PATH.compare(prevRow.session_id, result.session_id)}><ArrowLeftRight />เทียบกับรอบก่อน</Link></Button>}
    </div>
    {data.metaStatus === "failed" && <ErrorPanel tone="info" className="mb-5" what="โหลดคำอธิบายระดับและคำแนะนำไม่สำเร็จ" why="ระดับ ค่าที่วัดได้ และหลักฐานยังครบ แต่คำอ่านและคำแนะนำของแต่ละเกณฑ์ยังไม่ขึ้น"
      actions={<Button size="sm" variant="soft" onClick={data.retryMeta}><RefreshCw />ลองโหลดอีกครั้ง</Button>} />}

    {/* reading order = the feedback loop: where am I going (goal) → how am I going (levels and evidence) → where to
        next (coach), then the detail. It follows the 3-layer feedback design in the thesis (ch1 §1.3.4). */}
    <StepNav />
    <div className="space-y-14">
      <Goal result={result} />
      <Outcome result={result} onPick={pick} />
      <NextStep result={result} seek={seek} onOpen={pick} />
      <Cards result={result} active={active} setActive={setActive} seek={seek} />
      <div ref={studio} id="evidence" tabIndex={-1} className="scroll-mt-36 outline-none"><EvidenceStudio result={result} player={player} /></div>
    </div>
    </div>
    <AnimatePresence>{back && studioSeen && <motion.div key="back" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
      className="fixed bottom-[84px] right-4 z-40 lg:bottom-6 lg:right-6">
      <Button className="shadow-lift" onClick={goBack}><Undo2 />กลับไปที่เดิม</Button>
    </motion.div>}</AnimatePresence>
  </Shell></R.Provider>;
}

/* ---------- The real video: one <video>, retried a few times (a just-finished video may need a moment) ---------- */

const PLAYER_RETRY_MS = [2_000, 5_000, 10_000];

function useVideo() {
  const el = useRef<HTMLVideoElement | null>(null);
  const [t, setT] = useState(0);
  const [ready, setReady] = useState(false);
  const [playing, setPlaying] = useState(false);
  const seek = useCallback((s: number) => {
    const v = el.current; if (!v) return;
    v.currentTime = Math.max(0, s);
    void v.play().catch(() => {}); // autoplay may be refused: the time still moves
    setT(v.currentTime);
  }, []);
  return { el, t, setT, ready, setReady, playing, setPlaying, seek };
}
type Player = ReturnType<typeof useVideo>;

function SessionVideo({ url, player }: { url: string; player: Player }) {
  const [attempt, setAttempt] = useState(0);
  const [waiting, setWaiting] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(() => { setWaiting(false); setAttempt((n) => n + 1); }, PLAYER_RETRY_MS[attempt]);
    return () => clearTimeout(timer);
  }, [waiting, attempt]);
  if (failed) return <div className="grid aspect-video place-items-center rounded-2xl bg-white/[0.06] p-6 text-center ring-1 ring-white/10">
    <div><VideoOff className="mx-auto size-8 text-white/60" /><p className="mt-3 text-sm text-white/80">เปิดวิดีโอของรอบนี้ไม่ได้ ถ้ารอบนี้เก่ากว่าระยะเก็บวิดีโอ (Guest 7 วัน สมาชิก 30 วัน) วิดีโออาจถูกลบอัตโนมัติแล้ว คุณยังอ่านเวลาในหลักฐานและข้อเสนอแนะได้</p>
      <Button size="sm" variant="outlineLight" className="mt-4" onClick={() => { setAttempt(0); setFailed(false); }}><RefreshCw />ลองเปิดวิดีโออีกครั้ง</Button></div>
  </div>;
  const src = attempt ? `${url}${url.includes("?") ? "&" : "?"}retry=${attempt}` : url;
  return <div className="relative">
    <video key={attempt} ref={player.el} className="aspect-video w-full rounded-2xl bg-black ring-1 ring-white/10" controls playsInline preload="metadata" src={src}
      aria-label="วิดีโอการซ้อม" onLoadedMetadata={() => player.setReady(true)} onTimeUpdate={(e) => player.setT(e.currentTarget.currentTime)}
      onPlay={() => player.setPlaying(true)} onPause={() => player.setPlaying(false)}
      onError={() => { player.setReady(false); if (attempt < PLAYER_RETRY_MS.length) { setWaiting(true); return; } setFailed(true); }} />
    {waiting && <p className="absolute inset-x-3 top-3 rounded-xl bg-navy/80 px-3 py-2 text-xs text-white backdrop-blur" role="status">กำลังลองเปิดวิดีโออีกครั้ง…</p>}
  </div>;
}

/** A time from the evidence: a button that seeks when the video plays, plain text otherwise. */
function TimeChip({ start, end, seek, note, className }: { start: number; end?: number; seek: Seek; note?: string | null; className?: string }) {
  const label = end == null || end - start < 0.05 ? fmtTime(start) : `${fmtTime(start)} – ${fmtTime(end)}`;
  const body = <><Play className="size-3 fill-current" /><span className="tabular-nums">{label}</span>{note && <span className="font-normal opacity-70">· {note}</span>}</>;
  return seek ? <button type="button" onClick={() => seek(start)} aria-label={`ไปยังเวลา ${label}${note ? ` ${note}` : ""}`}
    className={cn("inline-flex min-h-8 items-center gap-1 rounded-full bg-white px-2.5 py-1 text-xs font-semibold text-brand shadow-card transition-colors hover:bg-brand hover:text-white", className)}>{body}</button>
    : <span className={cn("inline-flex min-h-8 items-center gap-1 rounded-full bg-white px-2.5 py-1 text-xs font-semibold text-muted ring-1 ring-inset ring-line", className)} data-time-text>
      <Clock3 className="size-3" /><span className="tabular-nums">{label}</span>{note && <span className="font-normal opacity-70">· {note}</span>}</span>;
}

/* ---------- 1. Reveal ---------- */

function Reveal({ result, onDone, onSkip }: { result: Result; onDone: () => void; onSkip: () => void }) {
  const still = useReducedMotion();
  const ok = result.criteria.filter((c) => c.status === "ok").length;
  const { prev } = useR();
  const improved = result.criteria.filter((c) => c.level != null && prev?.[c.code] != null && c.level > prev[c.code]!);
  const box = useRef<HTMLDivElement>(null);
  useFocusTrap(box, useIsPresent());              // keyboard stays on the overlay until it starts to close
  const finish = useRef(onDone);
  finish.current = onDone;                       // the timer calls the latest one (the round list may refresh meanwhile)
  useEffect(() => {
    if (still) return;                           // reduced motion: a still screen, closed by the buttons or Esc
    // celebrate finishing a round (practice), never a level going up
    const fire = window.setTimeout(() => {
      confetti({ particleCount: 110, spread: 80, origin: { y: 0.62 }, colors: ["#2823ef", "#d4f53c", "#ffffff", "#9491f7"], scalar: 0.9 });
    }, 1300);
    const end = window.setTimeout(() => finish.current(), 4600);
    return () => { window.clearTimeout(fire); window.clearTimeout(end); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return <motion.div ref={box} role="dialog" aria-modal="true" aria-label="ผลการซ้อมรอบนี้" className="bg-navy-gradient fixed inset-0 z-[60] grid place-items-center overflow-hidden px-6 text-white"
    initial={{ opacity: 1 }} exit={still ? { opacity: 0, transition: { duration: 0.15 } } : { clipPath: "circle(0% at 50% 50%)", transition: { duration: 0.6, ease: [0.7, 0, 0.3, 1] } }}
    style={{ clipPath: "circle(150% at 50% 50%)" }}>
    <div className="grid-lines pointer-events-none absolute inset-0 [mask-image:radial-gradient(ellipse_at_center,black_20%,transparent_70%)]" />
    <SkipButton onSkip={onSkip} label="ข้ามไปดูผล" />
    <div className="relative flex flex-col items-center text-center">
      <motion.div initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 180, damping: 16 }}>
        <PPre pose="cheer" prop="flag" size={160} color="white" />
      </motion.div>
      <motion.h1 className="mt-6 text-4xl font-bold sm:text-5xl" initial={{ y: 24, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ delay: 0.35 }}>
        ซ้อมจบอีก 1 รอบ!
      </motion.h1>
      <motion.p className="mt-3 text-lg text-white/75" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.7 }}>
        วิเคราะห์ได้ <b className="text-lime"><CountUp to={ok} duration={0.8} /></b> จาก 8 เกณฑ์
        {improved.length > 0 && <> · ดีขึ้นจากรอบก่อน <b className="text-lime">{improved.length}</b> เกณฑ์</>}
      </motion.p>
      <motion.div className="mt-6 flex max-w-xl flex-wrap justify-center gap-2" initial="h" animate="s" variants={{ s: { transition: { staggerChildren: 0.07, delayChildren: 1 } } }}>
        {result.criteria.map((c) => { const t = levelTone(c.level);
          return <motion.span key={c.code} variants={{ h: { y: 8, opacity: 0 }, s: { y: 0, opacity: 1 } }} data-reveal-chip={c.level ?? "na"}
            className={cn("inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-semibold", !t && "border border-dashed border-white/50 text-white/70")}
            style={t ? { background: t.solid, color: t.on } : undefined}>
            {t ? <t.Icon aria-hidden className="size-3.5" /> : <HelpCircle aria-hidden className="size-3.5" />}
            {SHORT_NAME[c.code]} <span className="tabular-nums">{c.level ?? "?"}</span>{t && <span className="font-normal opacity-80">{t.word}</span>}
          </motion.span>; })}
      </motion.div>
      <Button variant="lime" size="lg" className="mt-8" onClick={onDone}>ดูผลเลย <ArrowRight /></Button>
    </div>
  </motion.div>;
}

/* ---------- 1b. Stage lights moment (first round of the week only) ---------- */

function StageMoment({ stage, onDone }: { stage: StageState; onDone: () => void }) {
  const [ready, setReady] = useState(false);
  const before = stage.weeks.at(-2)?.lights ?? 0;
  const kept = before >= stage.lights; // already full last week: replay the power-up instead of claiming a new light
  const full = stage.lights >= MAX_LIGHTS;
  const box = useRef<HTMLDivElement>(null);
  useFocusTrap(box, useIsPresent());
  return <motion.div ref={box} className="fixed inset-0 z-[60] grid place-items-center overflow-y-auto bg-navy-950 px-5 py-10 text-white"
    initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, transition: { duration: 0.4 } }} role="dialog" aria-modal="true" aria-label="ไฟเวทีสัปดาห์นี้">
    <SkipButton onSkip={onDone} />
    <div className="w-full max-w-xl text-center">
      <p className="text-sm font-semibold text-lime">รอบแรกของสัปดาห์</p>
      <StageLights lights={stage.lights} sequence from={kept ? 0 : before} sound onDone={() => setReady(true)} className="mt-4 shadow-[0_40px_120px_-30px_rgb(212_245_60/0.35)]" />
      <motion.div initial={{ opacity: 0, y: 10 }} animate={ready ? { opacity: 1, y: 0 } : {}} className="mt-6">
        <h2 className="text-3xl font-bold sm:text-4xl">{kept && full ? "เวทียังสว่างเต็ม 5 ดวง!" : full ? "ไฟเวทีครบ 5 ดวง!" : `ไฟดวงที่ ${stage.lights} ติดแล้ว!`}</h2>
        <p className="mt-2 text-white/70">ซ้อมติดต่อกัน <b className="text-lime">{stage.streak}</b> สัปดาห์{stage.best > stage.streak ? ` · สถิติสูงสุด ${stage.best}` : stage.streak > 1 ? " · สถิติใหม่ของคุณ" : ""}</p>
        <p className="mt-1 text-xs text-white/45">ไฟเวทีนับจากความสม่ำเสมอในการซ้อม ไม่ใช่ระดับผล</p>
        <Button variant="lime" size="lg" className="mt-6" onClick={onDone}>ดูผลต่อ <ArrowRight /></Button>
      </motion.div>
    </div>
  </motion.div>;
}

/* ---------- 2. The three steps: nav and headings ---------- */

const STEPS: { id: string; n?: number; label: string; Icon?: LucideIcon }[] = [
  { id: "step-goal", n: 1, label: "เป้าหมาย" },
  { id: "step-result", n: 2, label: "ผลที่ได้" },
  { id: "step-next", n: 3, label: "ก้าวต่อไป" },
  { id: "result-criteria-section", label: "รายละเอียด", Icon: ListChecks },
  { id: "evidence", label: "หลักฐาน", Icon: Clapperboard },
];

/** Sticky in-page nav under the header: the three steps, then the detail. The part on screen is marked. */
function StepNav() {
  const [on, setOn] = useState(STEPS[0].id);
  useEffect(() => {
    const els = STEPS.map((s) => document.getElementById(s.id)).filter((e): e is HTMLElement => !!e);
    // keep every section that is in the band and mark the first in page order (the callback only lists changes)
    const inBand = new Set<string>();
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) { if (e.isIntersecting) inBand.add(e.target.id); else inBand.delete(e.target.id); }
      const top = STEPS.find((s) => inBand.has(s.id));
      if (top) setOn(top.id);
    }, { rootMargin: "-20% 0px -60% 0px" });
    els.forEach((e) => io.observe(e));
    return () => io.disconnect();
  }, []);
  const list = useRef<HTMLOListElement>(null);
  // on a phone the marked step may sit outside the nav's own sideways scroll: bring it in
  useEffect(() => { list.current?.querySelector('[aria-current="location"]')?.scrollIntoView({ block: "nearest", inline: "nearest" }); }, [on]);
  const go = (e: React.MouseEvent, id: string) => {
    e.preventDefault();
    const el = document.getElementById(id);
    el?.scrollIntoView({ block: "start" });
    el?.focus({ preventScroll: true });                       // keyboard users carry on inside the step, not in the nav
    history.replaceState(window.history.state, "", `#${id}`); // keep the router's own history state
    setOn(id);
  };
  return <nav aria-label="ส่วนของหน้าผล" className="sticky top-16 z-10 -mx-4 mb-8 overflow-x-auto [contain:inline-size] [scrollbar-width:none] bg-surface/90 px-4 py-2 backdrop-blur-md sm:-mx-6 sm:px-6 lg:top-20 lg:-mx-8 lg:px-8">
    <ol ref={list} className="flex w-max gap-1 rounded-full bg-white p-1 shadow-card">
      {STEPS.map((s) => { const cur = on === s.id;
        return <li key={s.id}><a href={`#${s.id}`} onClick={(e) => go(e, s.id)} aria-current={cur ? "location" : undefined}
          className={cn("flex min-h-9 items-center gap-2 rounded-full px-3 text-xs font-semibold transition-colors", cur ? "bg-navy text-white" : "text-muted hover:bg-surface hover:text-ink")}>
          {s.n ? <span className={cn("grid size-5 place-items-center rounded-full text-[11px] tabular-nums", cur ? "bg-lime text-navy" : "bg-brand-50 text-brand")}>{s.n}</span>
            : s.Icon && <s.Icon aria-hidden className="size-3.5" />}{s.label}</a></li>; })}
    </ol>
  </nav>;
}

/** A step heading: the number in a navy tile, the title, one line on what the step answers. */
function StepHead({ n, id, title, sub, children }: { n: number; id: string; title: string; sub: ReactNode; children?: ReactNode }) {
  return <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
    <div className="flex items-start gap-3">
      <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-xl bg-navy text-lg font-bold text-lime tabular-nums">{n}</span>
      <div><p className="text-xs font-semibold text-brand">ขั้นที่ {n} จาก 3</p>
        <h2 id={id} className="text-xl font-bold leading-tight sm:text-2xl">{title}</h2>
        <p className="mt-1 max-w-2xl text-sm text-muted">{sub}</p></div>
    </div>
    {children}
  </div>;
}

/* ---------- 2a. Step 1: the goal of this round (feed up) ---------- */

function Goal({ result }: { result: Result }) {
  const t1 = result.criteria.find((c) => c.code === "T1");
  const topics = [...result.topics].sort((a, b) => a.order - b.order);
  const figures: { key: string; label: string; value: number | null | undefined; Icon: LucideIcon; strong?: boolean }[] = [
    { key: "target", label: "เวลาเป้าหมาย", value: result.target_duration_s, Icon: Target, strong: true },
    { key: "speech", label: "เวลานำเสนอจริง", value: t1?.values.speech_span_s, Icon: Mic },
    { key: "clip", label: "ความยาวคลิป", value: result.duration_s, Icon: Clapperboard },
  ];
  return <section id="step-goal" tabIndex={-1} aria-labelledby="step-goal-h" className="scroll-mt-36 outline-none">
    <StepHead n={1} id="step-goal-h" title="เป้าหมายรอบนี้" sub="สิ่งที่ตั้งไว้ก่อนซ้อม ระบบใช้เทียบกับสิ่งที่พูดจริง: หัวข้อสำหรับเกณฑ์เนื้อหา เวลาเป้าหมายสำหรับเกณฑ์เวลา" />
    <div className="card grid grid-cols-1 gap-6 p-5 sm:p-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
      <div>
        <p className="mb-3 flex items-center gap-2 text-sm font-semibold"><ListOrdered aria-hidden className="size-4 text-brand" />หัวข้อตามแผน
          {topics.length > 0 && <span className="font-normal text-muted">{topics.length} หัวข้อ</span>}</p>
        {topics.length === 0 ? <p className="rounded-xl bg-surface p-4 text-sm text-muted">รอบนี้ไม่ได้ยืนยันหัวข้อ จึงไม่มีการเทียบลำดับและความครอบคลุมของหัวข้อ</p>
          : <ol className="flex flex-wrap gap-2" data-goal-topics>
            {topics.map((t) => <li key={t.id} className="flex min-h-9 items-center gap-2 rounded-full bg-surface py-1 pl-1 pr-3.5 text-sm">
              <span className="grid size-7 shrink-0 place-items-center rounded-full bg-white text-xs font-bold text-brand tabular-nums shadow-card">{t.order}</span>
              {t.title}</li>)}
          </ol>}
      </div>
      <div className="border-t border-line pt-5 lg:border-l lg:border-t-0 lg:pl-6 lg:pt-0">
        <p className="mb-3 flex items-center gap-2 text-sm font-semibold"><Clock3 aria-hidden className="size-4 text-brand" />เวลา</p>
        <dl className="grid grid-cols-3 gap-3 lg:grid-cols-1">
          {figures.map((f) => <div key={f.key} data-figure={f.key} className="flex flex-col justify-between gap-0.5 lg:flex-row lg:items-baseline">
            <dt className="flex items-center gap-1.5 text-xs text-muted"><f.Icon aria-hidden className="size-3.5 shrink-0" />{f.label}</dt>
            <dd className={cn("tabular-nums text-ink", f.strong ? "text-2xl font-bold" : "text-xl font-semibold")}>{f.value != null ? fmtDuration(f.value) : "–"}</dd>
          </div>)}
        </dl>
        <p className="mt-4 flex gap-2 border-t border-line pt-4 text-xs text-muted"><Info aria-hidden className="mt-0.5 size-3.5 shrink-0" />ไม่มีคะแนนรวม แต่ละเกณฑ์มีระดับ 1–4 ของตัวเอง พร้อมหลักฐานจากวิดีโอที่กดดูได้</p>
      </div>
    </div>
  </section>;
}

/* ---------- 2b. Step 2: what you got (feed back: levels, and the evidence behind them) ---------- */

/* the comparison with the previous round: up is green, down is orange (a signal to go and look, not a verdict) */
const BOX = {
  up: { label: "ดีขึ้นจากรอบก่อน", Icon: ArrowUp, cls: "bg-level-4-soft text-level-4-ink" },
  same: { label: "คงที่", Icon: Equal, cls: "bg-brand-50 text-brand" },
  down: { label: "ลดลงจากรอบก่อน", Icon: ArrowDown, cls: "bg-level-2-soft text-level-2-ink" },
  na: { label: "วิเคราะห์ไม่ได้", Icon: HelpCircle, cls: "border border-dashed border-faint text-muted" },
  none: { label: "เทียบไม่ได้", Icon: Minus, cls: "bg-surface text-muted" },
} as const;

const PREV_TEXT: Record<Exclude<PrevState, "ok">, string> = {
  loading: "กำลังโหลดรอบก่อน…",
  failed: "โหลดรายการรอบก่อนไม่สำเร็จ จึงยังเทียบไม่ได้ ลองโหลดหน้านี้อีกครั้ง",
  first: "รอบนี้เป็นรอบแรก ยังไม่มีรอบก่อนให้เทียบ ซ้อมอีกรอบแล้วจะเห็นว่าแต่ละเกณฑ์ดีขึ้น คงที่ หรือลดลง",
  "other-rubric": "รอบก่อนหน้าใช้เกณฑ์คนละรุ่นกับรอบนี้ จึงเทียบระดับกันไม่ได้",
};

function Outcome({ result, onPick }: { result: Result; onPick: (c: CriterionCode) => void }) {
  const { prev, prevRow, prevState } = useR();
  const by = (code: CriterionCode) => result.criteria.find((c) => c.code === code) ?? EMPTY(code);
  // every one of the 8 criteria lands in exactly one box
  const counts = result.criteria.reduce((a, c) => {
    const p = prev?.[c.code];
    if (c.level == null) a.na++; else if (p == null) a.none++; else if (c.level > p) a.up++; else if (c.level < p) a.down++; else a.same++;
    return a;
  }, { up: 0, same: 0, down: 0, na: 0, none: 0 });
  // with a previous round: up / same / down always show, the other two only when they hold a criterion
  const keys = (["up", "same", "down", "na", "none"] as const).filter((k) => k === "up" || k === "same" || k === "down" || counts[k] > 0);
  const perLevel = (l: number) => result.criteria.filter((c) => c.status === "ok" && c.level === l).length;
  return <section id="step-result" tabIndex={-1} aria-labelledby="step-result-h" className="scroll-mt-36 outline-none">
    <StepHead n={2} id="step-result-h" title="ผลที่ได้" sub="ระดับ 1–4 ของแต่ละเกณฑ์ ระบบคิดจากค่าที่วัดได้ตามเกณฑ์ที่กำหนดไว้แน่นอน AI ไม่ได้เป็นผู้ให้ระดับ" />
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[400px_minmax(0,1fr)]">
      <div className="card flex flex-col p-5">
        <p className="text-sm font-semibold">ภาพรวม 8 เกณฑ์</p>
        <p className="text-xs text-muted">ยิ่งกว้างยิ่งใกล้ระดับ 4 · กดชื่อเกณฑ์เพื่อเปิดการ์ด</p>
        <Radar className="mx-auto my-3" criteria={result.criteria} previous={prev} size={360} onPick={onPick} />
        <div className="flex flex-wrap justify-center gap-4 text-xs text-muted">
          <span className="flex items-center gap-1.5"><span className="h-1 w-5 rounded bg-brand" />รอบนี้</span>
          {prev && <span className="flex items-center gap-1.5"><span className="h-0 w-5 border-t-2 border-dashed border-faint" />รอบก่อน</span>}
          <span className="flex items-center gap-1.5"><span className="size-3 rounded-full border-[1.5px] border-dashed border-faint" />วิเคราะห์ไม่ได้</span>
        </div>
        {/* the level words once, so colour is never the only signal */}
        <ul aria-label="ความหมายของสีระดับ" className="mt-4 grid grid-cols-2 gap-2 border-t border-line pt-4 text-xs" data-level-legend>
          {([4, 3, 2, 1] as const).map((l) => { const t = LEVEL_TONE[l];
            return <li key={l} className="flex items-center gap-2">
              <span className="grid size-6 shrink-0 place-items-center rounded-lg" style={{ background: t.solid, color: t.on }}><t.Icon aria-hidden className="size-3.5" /></span>
              <span><b className="font-semibold">ระดับ {l} {t.word}</b> <span className="text-muted">· {perLevel(l)} เกณฑ์</span></span>
            </li>; })}
        </ul>
      </div>
      <section className="card p-5 sm:p-6" aria-label="แผนที่ทักษะ">
        <div className="space-y-5">
          {SKILLS.map((s) => <div key={s.key}>
            <p className="mb-1.5 flex items-center gap-2.5"><SkillIcon skill={s.key} className="size-8 rounded-lg [&_svg]:size-4" />
              <b className="text-sm">{s.label}</b><span className="text-xs text-muted">{SKILL_STYLE[s.key].tagline}</span></p>
            <ul className="space-y-0.5">{s.codes.map((code) => <OutcomeRow key={code} c={by(code)} onPick={onPick} />)}</ul>
          </div>)}
        </div>
      </section>
    </div>
    <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-3 rounded-2xl bg-white px-5 py-4 shadow-card" data-compare>
      <p className="text-sm font-semibold">{prevRow ? `เทียบกับรอบ ${thDate(prevRow.created_at)}` : "เทียบกับรอบก่อน"}</p>
      {prevState !== "ok" ? <p className="text-sm text-muted" data-compare-state={prevState}>{PREV_TEXT[prevState]}</p>
      : <><ul className="flex flex-wrap gap-2" aria-label="จำนวนเกณฑ์เมื่อเทียบกับรอบก่อน">
        {keys.map((k) => { const b = BOX[k];
          return <li key={k} data-box={k} className={cn("flex items-center gap-1.5 rounded-full py-1 pl-3 pr-1.5 text-xs font-semibold", b.cls)}>
            <b.Icon aria-hidden className="size-3.5" />{b.label} <span className="tabular-nums">{counts[k]} เกณฑ์</span>
            <HelpTip label={`ความหมายของคำว่า ${b.label}`} href={`${PATH.how}#levels`}>{TERM[b.label]}</HelpTip>
          </li>; })}
      </ul>
      <p className="w-full text-xs text-muted">ใช้เกณฑ์รุ่นที่เทียบกันได้ · ระดับที่ระบบวัดได้ ไม่ใช่หลักฐานว่าทักษะเพิ่มขึ้น</p></>}
      {prevRow && prevRow.rubric_version !== result.versions.rubric && <p className="w-full text-xs text-muted" data-rubric-note>{MIXED_RUBRIC_NOTE}</p>}
    </div>
  </section>;
}

/** One criterion in step 2: the level (number, and the word with its icon), name, short reading, change from last round. */
function OutcomeRow({ c, onPick }: { c: Criterion; onPick: (c: CriterionCode) => void }) {
  const { meta, prev } = useR();
  const t = levelTone(c.level);
  const na = c.status !== "ok" || c.level == null;
  return <li><button type="button" onClick={() => onPick(c.code)} data-outcome={c.code}
    className="group flex min-h-12 w-full items-center gap-3 rounded-xl px-2 py-2 text-left transition-colors hover:bg-surface">
    <span className="min-w-0 flex-1">
      <span className="block text-sm font-semibold leading-snug">{CRITERION_NAME[c.code]}</span>
      <span className="block truncate text-xs text-muted">{na ? (c.reason ?? "วิเคราะห์ไม่ได้ในรอบนี้") : readLine(c, meta[c.code])}</span>
    </span>
    <span className="flex shrink-0 items-center gap-1.5">
      <span className="hidden md:inline-flex"><DeltaTag before={prev?.[c.code]} now={c.level} /></span>
      {!na && <LevelWord level={c.level} />}
      <span className={cn("grid size-8 place-items-center rounded-lg text-sm font-bold tabular-nums", na && "border-[1.5px] border-dashed border-faint text-faint")}
        style={t && !na ? { background: t.solid, color: t.on } : undefined}>{na ? "?" : c.level}</span>
    </span>
    <ChevronRight aria-hidden className="size-4 shrink-0 text-faint transition-colors group-hover:text-brand" />
  </button></li>;
}

/** A coach time inside a sentence: the chip keeps the line height, and an invisible margin (::before) makes the tap
    area at least 24 px tall. */
function ClockButton({ seconds, label, seek, dark }: { seconds: number; label: string; seek: (s: number) => void; dark?: boolean }) {
  return <button type="button" onClick={() => seek(seconds)} aria-label={`ไปยังเวลา ${label} ที่โค้ชอ้าง`}
    className={cn("relative mx-0.5 inline-flex items-center gap-0.5 rounded-md px-1.5 text-[0.85em] font-semibold leading-snug tabular-nums transition-colors before:absolute before:-inset-1 before:content-['']",
    dark ? "bg-lime text-navy hover:bg-lime-300" : "bg-brand-50 text-brand hover:bg-brand hover:text-white")}>
    <Play className="size-3 fill-current" />{label}</button>;
}

function CoachLine({ text, seek, dark }: { text: string; seek: Seek; dark?: boolean }) {
  return <>{splitClocks(text).map((p, i) => typeof p === "string" ? <span key={i}>{p}</span>
    : seek ? <ClockButton key={i} seconds={p.seconds} label={p.label} seek={seek} dark={dark} />
    : <span key={i} className={cn("mx-0.5 rounded-md px-1.5 text-[0.85em] font-semibold tabular-nums", dark ? "bg-white/10" : "bg-surface text-muted")}>{p.label}</span>)}</>;
}

function HeadShare({ c }: { c: Criterion }) {
  const v = c.values;
  return <ShareBar parts={[
    { label: "หันตรง", pct: v.front_pct ?? 0, color: "var(--color-brand)" },
    { label: "หันข้าง", pct: v.side_pct ?? 0, color: "var(--color-brand-300)" },
    { label: "ก้ม", pct: v.down_pct ?? 0, color: "var(--color-navy)" },
    { label: "เงย/อื่น ๆ", pct: v.up_other_pct ?? 0, color: "var(--color-brand-100)" },
  ]} />;
}

/* ---------- 4. Evidence studio ---------- */

const LANES: CriterionCode[] = ["C2", "S2", "S3", "N1", "N2"];

/** Where evidence sits on a timeline: the clip length, or (if the length is missing) the end of the last evidence,
    so the marks keep their order and spacing instead of sitting on a made-up 10-minute clip. */
function clipLength(r: Result): number {
  return r.duration_s || Math.max(1, ...r.criteria.flatMap((c) => c.evidence.map((e) => e.end_s)));
}

const EMPTY = (code: CriterionCode): Criterion => ({ code, skill: "content", status: "unanalyzable", level: null, values: {}, evidence: [], feedback_id: null, reason: null });

function EvidenceStudio({ result, player }: { result: Result; player: Player }) {
  const d = clipLength(result);
  const crit = (code: CriterionCode) => result.criteria.find((c) => c.code === code) ?? EMPTY(code);
  const seek: Seek = player.ready ? player.seek : null;
  const [hover, setHover] = useState<{ x: number; f: number; text: string } | null>(null);
  const [barAt, setBarAt] = useState(0);
  // mouse or keyboard: the tip sits over the mark and shifts left near the right edge, so it is never cut off
  const show = (el: HTMLElement, text: string) => {
    const box = el.closest<HTMLElement>("[data-lanes]");
    const x = (el.parentElement?.offsetLeft ?? 0) + el.offsetLeft;
    setHover({ x, f: box ? Math.min(1, x / box.clientWidth) : 0, text });
  };
  const bins = useMemo(() => {
    const n = 48, out = Array(n).fill(0) as number[];
    for (const code of ["S2", "S3"] as const) for (const e of crit(code).evidence) out[Math.min(n - 1, Math.floor((e.start_s / d) * n))]++;
    const max = Math.max(...out, 1); return out.map((v) => v / max);
  }, [result]); // eslint-disable-line react-hooks/exhaustive-deps
  const highlights = useMemo(() => buildHighlights(result), [result]);
  const pct = (s: number) => `${(s / d) * 100}%`;

  return <section className="relative overflow-hidden rounded-panel bg-navy p-5 text-white sm:p-7">
    <div aria-hidden className="absolute -left-32 -top-32 size-96 rounded-full bg-brand/40 blur-3xl" />
    <SectionTitle dark eyebrow="ห้องดูหลักฐาน" title="ทุกระดับมีหลักฐาน กดดูได้ทันที" className="relative" />
    <div className="relative grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="min-w-0 space-y-4">
        {result.video_url ? <SessionVideo url={result.video_url} player={player} />
          : <div className="grid aspect-video place-items-center rounded-2xl bg-white/[0.06] p-6 text-center ring-1 ring-white/10" data-no-video>
            <div><VideoOff className="mx-auto size-8 text-white/60" /><p className="mt-3 font-semibold">รอบนี้ไม่มีวิดีโอสำหรับเปิดดู</p>
              <p className="mt-1 text-sm text-white/65">วิดีโออาจถูกลบอัตโนมัติแล้ว (Guest เก็บ 7 วัน สมาชิก 30 วัน) ผล หลักฐาน และคำแนะนำยังอ่านได้ครบ</p></div>
          </div>}
        <div className="relative rounded-2xl bg-white/[0.04] p-4 ring-1 ring-white/10" onMouseLeave={() => setHover(null)} aria-label="แถบเวลาหลักฐานทุกเกณฑ์" role="group" data-playing={player.playing ? "true" : "false"}>
          <div className="mb-2 flex items-center justify-between gap-3 text-xs text-white/60"><span>ความหนาแน่นของช่วงหยุดและเสียงเติม</span><span className="shrink-0 whitespace-nowrap tabular-nums">{fmtClock(player.t)}{result.duration_s != null && <> / {fmtDuration(result.duration_s)}</>}</span></div>
          <div className="flex h-8" data-density {...(seek ? { role: "toolbar", "aria-label": "ความหนาแน่นของช่วงหยุดและเสียงเติม ใช้ลูกศรซ้ายขวาเลือกช่วง", onKeyDown: (e: React.KeyboardEvent<HTMLElement>) => roveKeys(e, setBarAt) } : {})}>
            {/* without a video the bars and markers only show where things happened: plain shapes, not buttons.
                With one, each bar's button is a full-height column and the columns cover the strip without gaps, so
                the whole strip can be tapped: a tap jumps to the time under the finger, Enter to the start of the bar. */}
            {bins.map((v, i) => { const bar = <span className="mt-auto w-full rounded-t-[2px] bg-lime group-hover:bg-white" style={{ opacity: 0.18 + v * 0.82, height: `${10 + v * 90}%` }} />;
              const from = (i / bins.length) * d;
              return seek ? <button key={i} type="button" data-rove tabIndex={i === barAt ? 0 : -1} aria-label={`ไปที่ ${fmtClock(from)}`} className="group flex flex-1 px-px"
                onClick={(e) => { setBarAt(i); seek(e.detail === 0 ? from : timeUnder(e, d)); }}>{bar}</button>
                : <span key={i} aria-hidden className="flex flex-1 px-px">{bar}</span>; })}
          </div>
          <div className="relative mt-3 space-y-2" data-lanes>
            {LANES.map((code) => <Lane key={code} code={code} c={crit(code)} seek={seek} pct={pct} show={show} hide={() => setHover(null)} />)}
            <div className="pointer-events-none absolute inset-y-0 left-[88px] right-0">
              <div className="absolute inset-y-[-6px] w-0.5 rounded-full bg-lime shadow-[0_0_12px_var(--color-lime)]" style={{ left: pct(Math.min(player.t, d)) }} />
            </div>
            <AnimatePresence>{hover && <motion.div initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
              className="pointer-events-none absolute -top-9 z-10 whitespace-nowrap rounded-lg bg-white px-2 py-1 text-xs font-semibold text-ink shadow-lift" style={{ left: hover.x, x: `-${hover.f * 100}%` }}>{hover.text}</motion.div>}</AnimatePresence>
          </div>
        </div>
      </div>
      <div className="min-w-0 space-y-4">
        <div className="rounded-2xl bg-white/[0.04] p-4 ring-1 ring-white/10">
          <p className="mb-3 flex items-center gap-2 font-semibold"><Zap className="size-4 text-lime" />จุดที่ควรดู</p>
          {highlights.length === 0 && <p className="text-sm text-white/60">รอบนี้ไม่มีจุดเวลาจากหลักฐานให้ดู</p>}
          <ol className="space-y-1.5">
            {highlights.map((h, i) => {
              const body = <>
                <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-lime text-xs font-bold text-navy">{i + 1}</span>
                <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{h.title}</span><span className="text-xs text-white/55">{SHORT_NAME[h.code]} · {fmtClock(h.s)}</span></span>
              </>;
              // without a playable video the list only names the moments (no buttons that do nothing)
              return <li key={i}>{seek
                ? <button type="button" onClick={() => seek(h.s)} className="group flex w-full items-center gap-3 rounded-xl p-2 text-left transition-colors hover:bg-white/10">
                  {body}<Play className="size-4 text-lime opacity-0 transition-opacity group-hover:opacity-100" /></button>
                : <div className="flex items-center gap-3 p-2">{body}</div>}</li>;
            })}
          </ol>
          {highlights.length > 0 && !seek && <p className="mt-2 text-xs text-white/55">{result.video_url ? "กดได้เมื่อวิดีโอโหลดเสร็จ" : "รอบนี้ไม่มีวิดีโอให้เปิด จึงดูได้เฉพาะเวลา"}</p>}
        </div>
        <Transcript id={result.session_id} t={player.t} seek={seek} />
      </div>
    </div>
  </section>;
}

/** One criterion's marks on the evidence timeline. With a video: one Tab stop, arrow keys move between marks,
    and focus shows the same tip as the mouse. */
/** The clip time under a click on the density strip (the button's parent is the strip). */
function timeUnder(e: React.MouseEvent<HTMLElement>, d: number) {
  const box = e.currentTarget.parentElement!.getBoundingClientRect();
  return Math.max(0, Math.min(d, ((e.clientX - box.left) / box.width) * d));
}

function Lane({ code, c, seek, pct, show, hide }: {
  code: CriterionCode; c: Criterion; seek: Seek; pct: (s: number) => string; show: (el: HTMLElement, text: string) => void; hide: () => void;
}) {
  const [at, setAt] = useState(0);
  const focusAt = Math.min(at, c.evidence.length - 1);
  return <div className="grid grid-cols-[80px_minmax(0,1fr)] items-center gap-2">
    <span className="truncate text-xs font-medium text-white/75">{SHORT_NAME[code]}</span>
    <div className="@container relative h-6 rounded-md bg-white/[0.07]"
      {...(seek && c.evidence.length ? { role: "toolbar", "aria-label": `${SHORT_NAME[code]} ${c.evidence.length} จุด ใช้ลูกศรซ้ายขวาเลือกจุด`, onKeyDown: (e: React.KeyboardEvent<HTMLElement>) => roveKeys(e, setAt) } : {})}>
      {c.status !== "ok" && <span className="absolute inset-0 grid place-items-center rounded-md border border-dashed border-white/35 text-[11px] text-white/55">วิเคราะห์ไม่ได้</span>}
      {c.evidence.map((e, i) => { const text = `${fmtClock(e.start_s)} · ${e.label ?? e.note ?? SHORT_NAME[code]}`;
        // the mark keeps its real length; its button is the lane's full height and at least 24 px wide around it
        const span = parseFloat(pct(e.end_s - e.start_s));                // % of the clip
        const mid = `calc(${pct(e.start_s)} + ${span / 2}%)`;
        const mark = <span aria-hidden className="h-4 rounded-[3px] bg-brand-300 transition-colors group-hover:bg-lime group-focus-visible:bg-lime" style={{ width: `max(5px, ${span}cqw)` }} />;
        const box = "group absolute inset-y-0 grid -translate-x-1/2 place-items-center rounded-[3px]";
        return seek ? <button key={i} type="button" data-rove tabIndex={i === focusAt ? 0 : -1} onClick={() => { setAt(i); seek(e.start_s); }}
          onMouseEnter={(ev) => show(ev.currentTarget, text)} onFocus={(ev) => show(ev.currentTarget, text)} onBlur={hide}
          aria-label={`ไปยังเวลา ${fmtTime(e.start_s)} (${code} ${SHORT_NAME[code]}) ${e.label ?? e.note ?? ""}`}
          className={box} style={{ left: mid, width: `max(24px, ${span}cqw)` }}>{mark}</button>
          : <span key={i} aria-hidden onMouseEnter={(ev) => show(ev.currentTarget, text)} className={box} style={{ left: mid, width: `max(5px, ${span}cqw)` }}>{mark}</span>; })}
    </div>
  </div>;
}

function buildHighlights(r: Result) {
  // an unanalysable criterion can still carry evidence; it is never offered as a moment to look at
  const c = (code: CriterionCode) => r.criteria.find((x) => x.code === code && x.status === "ok") ?? EMPTY(code);
  const out: { s: number; code: CriterionCode; title: string }[] = [];
  const s2 = [...c("S2").evidence].sort((a, b) => (b.end_s - b.start_s) - (a.end_s - a.start_s))[0];
  if (s2) out.push({ s: s2.start_s, code: "S2", title: `เงียบนานสุด ${(s2.end_s - s2.start_s).toFixed(1)} วินาที` });
  const f = c("S3").evidence; let best = 0, at = 0;
  f.forEach((e, i) => { const n = f.filter((x) => x.start_s >= e.start_s && x.start_s < e.start_s + 20).length; if (n > best) { best = n; at = i; } });
  if (f[at]) out.push({ s: f[at].start_s, code: "S3", title: `เสียงเติมถี่ ${best} ครั้งใน 20 วินาที` });
  const n1 = c("N1"); if (n1.evidence[0]) out.push({ s: n1.evidence[0].start_s, code: "N1", title: n1.evidence[0].note ?? "มือนิ่งนาน" });
  const n2 = c("N2").evidence[0]; if (n2) out.push({ s: n2.start_s, code: "N2", title: n2.note ?? "หันออกจากกล้อง" });
  const s1 = c("S1").evidence[0]; if (s1) out.push({ s: s1.start_s, code: "S1", title: s1.note ?? "ช่วงพูดเร็ว" });
  return out.slice(0, 5);
}

/** GET /api/sessions/{id}/transcript: fillers marked, long pauses shown, each phrase seeks the video. */
function Transcript({ id, t, seek }: { id: string; t: number; seek: Seek }) {
  const [items, setItems] = useState<TranscriptItem[] | null | "error">(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    setItems(null);
    api.transcript(id, c.signal).then(setItems).catch(() => { if (!c.signal.aborted) setItems("error"); });
    return () => c.abort();
  }, [id, attempt]);
  const box = useRef<HTMLDivElement>(null);
  const still = useReducedMotion();
  const list = Array.isArray(items) ? items : [];
  const activeIdx = list.findIndex((x, i) => t >= x.start_s && t < (list[i + 1]?.start_s ?? Infinity));
  const [picked, setPicked] = useState<number | null>(null);         // phrase chosen with the arrow keys
  const focusAt = Math.min(picked ?? Math.max(0, activeIdx), Math.max(0, list.length - 1));
  // the box follows the phrase being played, but not for 5 s after the user scrolls it (a UI timing, not a threshold)
  const userAt = useRef(0);
  const mark = () => { userAt.current = Date.now(); };
  useEffect(() => {
    if (Date.now() - userAt.current < 5000) return;
    const el = box.current?.querySelector<HTMLElement>(`[data-i="${activeIdx}"]`);
    if (el && box.current) box.current.scrollTo({ top: el.offsetTop - box.current.clientHeight / 2, behavior: still ? "auto" : "smooth" });
  }, [activeIdx, still]);
  return <div className="rounded-2xl bg-white/[0.04] p-4 ring-1 ring-white/10" data-transcript>
    <p className="mb-2 font-semibold">บทพูดที่ถอดเสียง</p>
    <p className="mb-2 flex flex-wrap items-center gap-2 text-[11px] text-white/55"><mark className="rounded bg-lime/85 px-1 text-navy">เอ่อ</mark>เสียงเติม <span className="inline-flex items-center gap-0.5 rounded bg-white/15 px-1"><Pause aria-hidden className="size-2.5" />เงียบ</span>หยุดยาว</p>
    {items === null ? <div className="space-y-2" role="status" aria-label="กำลังโหลดบทพูด">{[0, 1, 2, 3].map((i) => <Skeleton key={i} dark className="h-4" />)}</div>
      : items === "error" ? <div className="text-sm text-white/70">โหลดบทพูดไม่สำเร็จ <button type="button" onClick={() => setAttempt((n) => n + 1)} className="ml-1 font-semibold text-lime hover:underline">ลองใหม่</button></div>
      : list.length === 0 ? <p className="text-sm text-white/60">รอบนี้ไม่มีบทพูดที่ถอดเสียงได้</p>
      : <div ref={box} className="relative h-56 overflow-y-auto pr-1 text-sm leading-7 text-white/85" onWheel={mark} onTouchStart={mark}
        onPointerDown={(e) => { if (e.target === e.currentTarget) mark(); }}
        {...(seek ? { role: "group", "aria-label": "บทพูด ใช้ลูกศรขึ้นลงเลือกวลี", onKeyDown: (e: React.KeyboardEvent<HTMLElement>) => { mark(); roveKeys(e, setPicked); } } : {})}>
        {list.map((x, i) => { const cls = cn("rounded px-0.5 text-left transition-colors", x.is_filler && "bg-lime/85 font-semibold text-navy", i === activeIdx && "bg-white text-navy");
          return <span key={i} data-i={i}>
            {seek ? <button type="button" data-rove tabIndex={i === focusAt ? 0 : -1} onClick={() => { setPicked(null); seek(x.start_s); }} data-playing={i === activeIdx || undefined} className={cn(cls, !x.is_filler && "hover:bg-white/10")}>{x.is_filler ? <mark className="bg-transparent text-inherit">{x.text}</mark> : x.text}</button>
              : <span className={cls}>{x.is_filler ? <mark className="bg-transparent text-inherit">{x.text}</mark> : x.text}</span>}
            {x.pause_after_s != null && <span className="mx-1 inline-flex items-center gap-0.5 rounded bg-white/15 px-1 text-[11px]"><Pause aria-hidden className="size-2.5" />เงียบ {x.pause_after_s.toFixed(1)} วินาที</span>}{" "}
          </span>; })}
      </div>}
  </div>;
}

/* ---------- 2c. Step 3: where to next (feed forward: the AI coach, held to the evidence) ---------- */

/** "ควรปรับก่อน": the coach's focus items, then analysed criteria at level 1–2 the coach did not name, lowest first
    (3 at most). The first one is the spotlight. "ทำได้ดี": the coach's strengths, or the level-4 criteria when
    there is no coach. Then the coach's plan for the next round. The coach never sets a level (it only picks from
    the cards), so every item shows the card's own level. */
const BOARD_ROWS = 3;
type BoardItem = { code: CriterionCode | null; text: string | null };

function NextStep({ result, seek, onOpen }: { result: Result; seek: Seek; onOpen: (c: CriterionCode) => void }) {
  const coach = result.coach;
  const items = coach?.items ?? [];
  const focus: BoardItem[] = items.filter((i) => i.kind === "focus").map((i) => ({ code: i.code, text: i.text }));
  const named = new Set(focus.map((i) => i.code));
  const low = result.criteria.filter((c) => c.status === "ok" && c.level != null && c.level <= 2 && !named.has(c.code))
    .sort((a, b) => a.level! - b.level!);                       // stable: the same level keeps the skill order
  const fix: BoardItem[] = [...focus, ...low.map((c) => ({ code: c.code, text: null }))];
  const strong: BoardItem[] = coach ? items.filter((i) => i.kind === "strength").map((i) => ({ code: i.code, text: i.text }))
    : result.criteria.filter((c) => c.status === "ok" && c.level === 4).map((c) => ({ code: c.code, text: null }));
  const toCards = (e: React.MouseEvent) => {
    e.preventDefault(); history.replaceState(window.history.state, "", "#result-criteria");
    const h = document.getElementById("result-criteria"); h?.scrollIntoView({ block: "start" }); h?.focus({ preventScroll: true });
  };
  const [first, ...rest] = fix.slice(0, BOARD_ROWS);
  const anyOk = result.criteria.some((c) => c.status === "ok");
  const sub = coach && focus.length ? "โค้ช AI เลือกเรื่องที่ควรปรับและแผนรอบหน้าจากการ์ดรายเกณฑ์ ทุกเวลาที่อ้างผ่านการตรวจกับหลักฐานแล้ว และโค้ชไม่เปลี่ยนระดับ"
    : coach ? "รอบนี้โค้ช AI ไม่ได้เลือกเรื่องที่ควรปรับ จึงเรียงจากระดับที่ระบบวัด ส่วนจุดเด่นและแผนรอบหน้ามาจากโค้ช ซึ่งไม่เปลี่ยนระดับ"
    : "เรียงจากระดับที่ระบบวัด เริ่มจากเกณฑ์ที่ระดับต่ำที่สุด";
  return <section id="step-next" tabIndex={-1} aria-labelledby="step-next-h" className="scroll-mt-36 outline-none">
    <StepHead n={3} id="step-next-h" title="ก้าวต่อไป" sub={sub} />
    <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
      <section aria-label="สิ่งที่ควรปรับ" data-board="fix">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold"><Flag aria-hidden className="size-4 text-level-1-ink" />ควรปรับก่อน</h3>
        {!coach && <p className="mb-3 text-xs text-muted">รอบนี้ไม่มีสรุปจุดที่ควรปรับจากโค้ช (โค้ชตอบไม่ผ่านการตรวจหลักฐาน หรือปิดไว้) จึงเรียงจากระดับที่ระบบวัดแทน</p>}
        {!first ? <div className="card p-5 text-sm text-muted" data-board-empty={anyOk ? "none-low" : "none-analysed"}>
          {anyOk ? <><p className="font-semibold text-ink">รอบนี้ไม่มีเกณฑ์ที่ต้องรีบปรับ</p>
            <p className="mt-1">เกณฑ์ที่วิเคราะห์ได้ไม่มีระดับ 1–2 ลองเลือกเกณฑ์ที่อยากพัฒนาต่อจากการ์ดด้านล่าง</p></>
          : <><p className="font-semibold text-ink">รอบนี้วิเคราะห์ไม่ได้ทุกเกณฑ์</p>
            <p className="mt-1">จึงยังบอกไม่ได้ว่าควรปรับเรื่องใด ดูเหตุผลของแต่ละเกณฑ์ในการ์ดด้านล่าง แล้วลองอัดคลิปใหม่</p></>}
        </div> : <ol className="space-y-3">
          <Spotlight item={first} result={result} seek={seek} onOpen={onOpen} />
          {rest.map((it, i) => <FocusRow key={i} n={i + 2} item={it} result={result} seek={seek} onOpen={onOpen} />)}
        </ol>}
        <p className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          {fix.length > BOARD_ROWS && <span className="text-xs text-muted">ยังมีอีก {fix.length - BOARD_ROWS} เกณฑ์ในการ์ดด้านล่าง</span>}
          <a href="#result-criteria" className="inline-flex min-h-6 items-center font-semibold text-brand hover:underline" onClick={toCards}>เปิดข้อเสนอแนะรายเกณฑ์</a>
        </p>
      </section>
      <div className="space-y-5">
        <section aria-label="สิ่งที่ทำได้ดี" className="card overflow-hidden" data-board="strong">
          <h3 className="flex items-center gap-2 bg-level-4-soft px-5 py-3 text-sm font-semibold text-level-4-ink"><Trophy aria-hidden className="size-4" />ทำได้ดี</h3>
          {strong.length === 0 ? <p className="p-5 text-sm text-muted">{!anyOk ? "รอบนี้ยังไม่มีเกณฑ์ที่วิเคราะห์ได้" : coach ? "รอบนี้ไม่มีสรุปจุดเด่นจากโค้ช" : "รอบนี้ยังไม่มีเกณฑ์ระดับ 4 ดูเกณฑ์ที่ใช้ได้ในการ์ดด้านล่าง"}</p>
            : <ul className="divide-y divide-line">{strong.slice(0, BOARD_ROWS).map((it, i) => <StrengthRow key={i} item={it} result={result} seek={seek} onOpen={onOpen} />)}</ul>}
          {strong.length > BOARD_ROWS && <p className="border-t border-line px-5 py-3 text-xs text-muted">ยังมีอีก {strong.length - BOARD_ROWS} เกณฑ์ในการ์ดด้านล่าง</p>}
        </section>
        <Plan result={result} seek={seek} />
      </div>
    </div>
    {(coach?.hidden_count ?? 0) > 0 && <p className="mt-3 text-xs text-faint">ซ่อนคำแนะนำที่เกินจำนวนไว้ {coach!.hidden_count} ข้อ</p>}
  </section>;
}

/** The one thing to try first: the page's one dark, rich moment. Its evidence across the clip shows where to look. */
function Spotlight({ item, result, seek, onOpen }: { item: BoardItem; result: Result; seek: Seek; onOpen: (c: CriterionCode) => void }) {
  const { meta } = useR();
  const c = item.code ? result.criteria.find((x) => x.code === item.code) : undefined;
  const first = c?.evidence[0];
  // no scroll-in fade: the advice must be there for a full-page print or screenshot, not only once scrolled to
  return <li className="relative overflow-hidden rounded-panel bg-navy text-white shadow-lift" data-board-row={c?.code ?? "coach"} data-level={c?.level ?? "na"} data-spotlight>
    {/* a stage light from the top right, the brand's "spotlight" (static, no motion) */}
    <div aria-hidden className="pointer-events-none absolute inset-0 bg-[radial-gradient(60%_80%_at_88%_-10%,color-mix(in_srgb,var(--color-brand)_55%,transparent),transparent_70%)]" />
    <div aria-hidden className="grid-lines pointer-events-none absolute inset-0 opacity-60 [mask-image:linear-gradient(to_left,black,transparent_65%)]" />
    <div className="relative grid grid-cols-1 gap-4 p-5 sm:grid-cols-[minmax(0,1fr)_auto] sm:p-7">
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-lime px-3 py-1 text-xs font-semibold text-navy"><Crosshair aria-hidden className="size-3.5" />ลองเรื่องนี้ก่อน</span>
          {c && <span className="text-xs text-white/60">{SKILLS.find((s) => s.key === c.skill)?.label}</span>}
        </p>
        {c && <div className="mt-4 flex items-start gap-3">
          <LevelBadge level={c.level} className="size-12 rounded-xl text-xl" />
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1"><b className="text-lg leading-tight sm:text-xl">{CRITERION_NAME[c.code]}</b><FixWord item={item} level={c.level} /></p>
            <p className="mt-1 text-sm text-white/65" data-board-reading>{readLine(c, meta[c.code])}</p>
          </div>
        </div>}
        {item.text && <p className="mt-5 text-base font-medium leading-relaxed sm:text-lg"><CoachLine text={item.text} seek={seek} dark /></p>}
        {c && c.evidence.length > 0 && <div className="mt-5">
          <p className="mb-1.5 flex justify-between text-[11px] text-white/55"><span>หลักฐาน {c.evidence.length} จุดตลอดคลิป</span>{result.duration_s != null && <span className="tabular-nums">ความยาวคลิป {fmtDuration(result.duration_s)}</span>}</p>
          <MomentStrip evidence={c.evidence} duration={clipLength(result)} color="var(--color-lime)" className="bg-white/10" onSeek={seek ?? undefined} />
        </div>}
        {c && <div className="mt-5 flex flex-wrap gap-2">
          {seek && first && <Button size="sm" variant="lime" onClick={() => seek(first.start_s)} aria-label={`ดูหลักฐาน ${SHORT_NAME[c.code]} ที่ ${fmtTime(first.start_s)}`}>
            <Play className="fill-current" />ดูหลักฐาน <span className="tabular-nums">{fmtClock(first.start_s)}</span></Button>}
          <Button size="sm" variant="outlineLight" onClick={() => onOpen(c.code)} aria-label={`เปิดการ์ด ${CRITERION_NAME[c.code]}`}>เปิดการ์ด<ChevronDown /></Button>
        </div>}
      </div>
      <PPre pose="present" size={92} color="white" className="hidden self-end sm:block" />
    </div>
  </li>;
}

/** Under "ควรปรับก่อน" a level 3–4 card the coach picked says it is the coach's pick (a green "จุดแข็ง" would
    contradict the heading); the badge keeps the level. Otherwise the level word. */
function FixWord({ item, level }: { item: BoardItem; level: number | null }) {
  return item.text && (level ?? 0) >= 3
    ? <span data-coach-pick className="inline-flex items-center gap-1 rounded-full bg-brand-50 px-2 py-0.5 text-[11px] font-semibold text-brand"><Lightbulb className="size-3" />โค้ชแนะนำให้ลอง</span>
    : <LevelWord level={level} />;
}

/** Focus 2–3: a white card with the level tab on its left edge, beside the badge. */
function FocusRow({ n, item, result, seek, onOpen }: { n: number; item: BoardItem; result: Result; seek: Seek; onOpen: (c: CriterionCode) => void }) {
  const { meta } = useR();
  const c = item.code ? result.criteria.find((x) => x.code === item.code) : undefined;
  const first = c?.evidence[0];
  return <li className="card relative overflow-hidden p-4 sm:p-5" data-board-row={c?.code ?? "coach"} data-level={c?.level ?? "na"} data-focus={n}>
    <LevelTab level={c?.level} side="left" className="top-4 h-9 sm:top-5" />
    {c && <div className="flex items-start gap-3">
      <LevelBadge level={c.level} className="size-9 rounded-lg text-base" />
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1"><b className="leading-tight">{CRITERION_NAME[c.code]}</b><FixWord item={item} level={c.level} /></p>
        <p className="mt-0.5 text-sm text-muted" data-board-reading>{readLine(c, meta[c.code])}</p>
      </div>
    </div>}
    {item.text && <p className={cn("text-sm leading-relaxed", c && "mt-3")}><CoachLine text={item.text} seek={seek} /></p>}
    {c && <div className="mt-3 flex flex-wrap gap-2">
      {seek && first && <Button size="sm" variant="soft" onClick={() => seek(first.start_s)} aria-label={`ดูหลักฐาน ${SHORT_NAME[c.code]} ที่ ${fmtTime(first.start_s)}`}>
        <Play className="fill-current" />ดูหลักฐาน <span className="tabular-nums">{fmtClock(first.start_s)}</span></Button>}
      <Button size="sm" variant="ghost" className="ring-1 ring-inset ring-line" onClick={() => onOpen(c.code)} aria-label={`เปิดการ์ด ${CRITERION_NAME[c.code]}`}>เปิดการ์ด<ChevronDown /></Button>
    </div>}
  </li>;
}

/** A strength: level badge, name, the coach's words (or the card's reading), and the way into the card. */
function StrengthRow({ item, result, seek, onOpen }: { item: BoardItem; result: Result; seek: Seek; onOpen: (c: CriterionCode) => void }) {
  const { meta } = useR();
  const c = item.code ? result.criteria.find((x) => x.code === item.code) : undefined;
  return <li className="flex items-start gap-3 px-5 py-4" data-board-row={c?.code ?? "coach"} data-level={c?.level ?? "na"}>
    {c && <LevelBadge level={c.level} className="size-8 rounded-lg text-sm" />}
    <div className="min-w-0 flex-1">
      {c && <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-semibold leading-snug">{CRITERION_NAME[c.code]}<LevelWord level={c.level} /></p>}
      <p className="mt-0.5 text-sm leading-relaxed text-muted">{item.text ? <CoachLine text={item.text} seek={seek} /> : c ? <span data-board-reading>{readLine(c, meta[c.code])}</span> : null}</p>
    </div>
    {c && <button type="button" onClick={() => onOpen(c.code)} aria-label={`เปิดการ์ด ${CRITERION_NAME[c.code]}`}
      className="grid size-9 shrink-0 place-items-center rounded-lg text-faint transition-colors hover:bg-surface hover:text-brand"><ChevronDown className="size-4" /></button>}
  </li>;
}

/** The coach's plan for the next round, ticked off here and on the home page (useMissions). */
function Plan({ result, seek }: { result: Result; seek: Seek }) {
  const plans = result.coach?.items.filter((i) => i.kind === "plan") ?? [];
  const [done, toggle] = useMissions(result.session_id);
  const all = plans.length > 0 && plans.every((_, i) => done.includes(i));
  return <section aria-label="เป้าหมายรอบถัดไป" className="card p-5">
    <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold"><ListChecks aria-hidden className="size-4 text-brand" />แผนซ้อมรอบหน้า
      {plans.length > 0 && <span className="ml-auto text-xs font-normal text-muted tabular-nums">ทำแล้ว {plans.filter((_, i) => done.includes(i)).length}/{plans.length}</span>}</h3>
    {plans.length === 0 && <p className="text-sm text-muted">รอบนี้ไม่มีแผนจากโค้ช ลองเลือก 1 เกณฑ์ที่อยากปรับจากการ์ดด้านล่าง แล้วซ้อมเฉพาะเรื่องนั้น</p>}
    <ul className="space-y-2">
      {plans.map((p, i) => { const on = done.includes(i);
        return <li key={i}>
          <label className={cn("flex cursor-pointer items-start gap-3 rounded-xl p-3 transition-colors", on ? "bg-surface text-muted" : "bg-brand-50/60 hover:bg-brand-50")}>
            <input type="checkbox" className="peer sr-only" checked={on} onChange={() => toggle(i)} />
            <span className={cn("mt-0.5 grid size-5 shrink-0 place-items-center rounded-md peer-focus-visible:outline-3 peer-focus-visible:outline-brand", on ? "bg-brand text-white" : "bg-white ring-1 ring-inset ring-brand/40")}>
              {on && <Check className="size-3.5" />}</span>
            <span className={cn("text-sm leading-relaxed", on && "line-through")}><CoachLine text={p.text} seek={null} /></span>
          </label>
          {/* the times as buttons sit under the goal, outside its label (a label may hold only its checkbox) */}
          {seek && splitClocks(p.text).some((x) => typeof x !== "string") && <p className="mt-1.5 flex flex-wrap items-center gap-1 pl-11 text-sm">
            {splitClocks(p.text).map((x, j) => typeof x === "string" ? null : <ClockButton key={j} seconds={x.seconds} label={x.label} seek={seek} />)}</p>}
        </li>; })}
    </ul>
    <Button className="mt-4 w-full" asChild><Link to={PATH.new}>{all ? "พร้อมแล้ว เริ่มซ้อมอีกครั้ง" : "เริ่มซ้อมอีกครั้ง"} <ArrowRight /></Link></Button>
  </section>;
}

/* ---------- 6. Criterion cards, grouped by the 4 skills ---------- */

function Cards({ result, active, setActive, seek }: {
  result: Result; active: CriterionCode | null; setActive: (c: CriterionCode | null) => void; seek: Seek;
}) {
  return <section id="result-criteria-section" tabIndex={-1} className="scroll-mt-36 outline-none">
    <h2 id="result-criteria" tabIndex={-1} className="sr-only scroll-mt-36">ผลรายเกณฑ์</h2>
    <SectionTitle eyebrow="รายละเอียด" title="เจาะลึกทีละเกณฑ์">
      <p className="max-w-md text-xs text-muted">จัดตาม 4 ด้าน กดการ์ดเพื่อดูค่าที่วัดได้ ค่าที่ใช้คิดระดับ และหลักฐานทุกจุด</p>
    </SectionTitle>
    <div className="space-y-8">
      {SKILLS.map((s) => { const mine = result.criteria.filter((c) => c.skill === s.key);
        if (!mine.length) return null;
        return <div key={s.key} data-skill-group={s.key}>
          <h3 className="mb-3 flex items-center gap-2.5"><SkillIcon skill={s.key} className="size-8 rounded-lg [&_svg]:size-4" />
            <span className="font-bold">{s.label}</span><span className="text-xs text-muted">{SKILL_STYLE[s.key].tagline} · {mine.length} เกณฑ์</span></h3>
          <div className="grid grid-cols-1 items-start gap-4 md:grid-cols-2">
            {mine.map((c) => <CriterionCard key={c.code} c={c} result={result} open={active === c.code} toggle={() => setActive(active === c.code ? null : c.code)} seek={seek} />)}
          </div>
        </div>; })}
    </div>
  </section>;
}

function CriterionCard({ c, result, open, toggle, seek }: { c: Criterion; result: Result; open: boolean; toggle: () => void; seek: Seek }) {
  const { meta: all, fb, metaStatus, prev } = useR();
  const meta = all[c.code];
  const reading = readCard(c, meta);
  const scored = new Set(meta?.scored_values ?? []);
  const values = Object.entries(c.values).filter(([, v]) => v != null);
  const na = c.status !== "ok";
  const keys = (meta?.scored_values ?? []).filter((k) => c.values[k] != null);
  const viz = na ? null : cardViz(c, result, seek, all);
  const advice = c.feedback_id ? fb[c.feedback_id] : undefined;
  const head = <>
      <LevelBadge level={c.level} className="size-12 rounded-xl text-xl" />
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-x-2 gap-y-1"><b className="text-base leading-tight sm:text-lg">{CRITERION_NAME[c.code]}</b><LevelWord level={c.level} /><DeltaTag before={prev?.[c.code]} now={c.level} /></span>
        <span className="mt-0.5 block text-sm text-muted" data-reading>{na ? "วิเคราะห์ไม่ได้ในรอบนี้" : reading ? [reading.word, reading.detail].filter(Boolean).join(" · ") : metaStatus === "loading" ? "กำลังโหลดคำอ่าน…" : `ระดับ ${c.level} จาก 4`}</span>
      </span></>;
  return <motion.article id={`card-${c.code}`} layout="position" data-criterion={c.code} data-level={c.level ?? "na"} tabIndex={-1}
    className={cn("@container relative scroll-mt-36 overflow-hidden rounded-panel outline-none", na ? "border-[1.5px] border-dashed border-faint bg-white/60" : "bg-white shadow-card", open && "ring-2 ring-brand", open && !na && "md:col-span-2")}>
    <LevelTab level={c.level} className="left-5 w-12" />
    {na ? <div className="flex w-full items-center gap-4 p-5">{head}</div>
      : <button type="button" onClick={toggle} aria-expanded={open} className="flex w-full items-center gap-4 p-5 text-left transition-colors hover:bg-surface/50">
        {head}
        <ChevronDown aria-hidden className={cn("size-5 shrink-0 text-faint transition-transform", open && "rotate-180 text-brand")} />
      </button>}
    {na ? <div className="mx-5 mb-5 flex gap-3 rounded-xl bg-surface p-3 text-sm text-muted"><Info className="mt-0.5 size-4 shrink-0" /><span>{c.reason ?? "ระบบมีข้อมูลไม่พอจะวัดเกณฑ์นี้ในรอบนี้"}</span></div>
      : <div className={cn("grid grid-cols-1 gap-5 px-5 pb-5", viz && c.code !== "C1" && "@lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] @lg:items-center")} data-card-body={viz ? "viz" : "text"}>
        {viz && <div className="min-w-0">{viz}</div>}
        <div className="min-w-0 space-y-3">
          <LevelMeter level={c.level} />
          {keys.length > 0 && <dl className="space-y-1">{keys.map((k) => <Val key={k} k={k} v={c.values[k]!} strong />)}</dl>}
          {advice && <div className="rounded-xl bg-brand-50/60 p-3" data-feedback><p className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-brand"><Lightbulb aria-hidden className="size-3.5" />คำแนะนำ</p>
            <p className="text-sm leading-relaxed">{advice}</p></div>}
          {c.feedback_id && !advice && metaStatus === "failed" && <p className="text-sm text-muted">โหลดคำแนะนำไม่สำเร็จ ลองโหลดอีกครั้งจากแถบด้านบน</p>}
        </div>
      </div>}
    <AnimatePresence initial={false}>
      {open && !na && <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
        <div className="grid grid-cols-1 gap-5 border-t border-line bg-surface/60 p-5 md:grid-cols-3">
          <div>
            <p className="mb-2 text-xs font-semibold text-muted">ค่าที่วัดได้</p>
            {!meta ? <>{/* without the criteria metadata the page cannot tell which value set the level: say so, never call them all "supporting" */}
              <p className="mb-2 text-xs text-muted" data-values-unsplit>{metaStatus === "loading" ? "กำลังโหลดว่าค่าใดใช้คิดระดับ…" : "ยังแยกไม่ได้ว่าค่าใดใช้คิดระดับ (โหลดคำอธิบายเกณฑ์ไม่สำเร็จ)"}</p>
              <dl className="space-y-1.5" data-values>{values.map(([k, v]) => <Val key={k} k={k} v={v!} />)}</dl>
            </> : <>
            <p className="mb-1.5 text-[11px] text-muted">ใช้คิดระดับ</p>
            <dl className="space-y-2" data-values="scored">{values.filter(([k]) => scored.has(k)).map(([k, v]) => <Val key={k} k={k} v={v!} strong />)}</dl>
            {values.some(([k]) => !scored.has(k)) && <>
              <p className="mb-2 mt-4 text-xs font-semibold text-muted">ข้อมูลประกอบ (ไม่ใช้ตัดสินระดับ)</p>
              <dl className="space-y-1.5" data-values="supporting">{values.filter(([k]) => !scored.has(k)).map(([k, v]) => <Val key={k} k={k} v={v!} />)}</dl>
            </>}</>}
          </div>
          <div className="space-y-3 md:col-span-2">
            {meta?.interpret?.explain && <p className="flex gap-2 text-sm text-muted"><Info className="mt-0.5 size-4 shrink-0" />{meta.interpret.explain}</p>}
            {c.code === "C2" && result.topics.length > 0 && <TopicTable topics={result.topics} seek={seek} />}
            {c.evidence.length > 0 && <div><p className="mb-2 text-xs font-semibold text-muted">หลักฐาน ({c.evidence.length})</p>
              <div className="flex flex-wrap gap-1.5" data-evidence>{c.evidence.slice(0, 12).map((e, i) => <TimeChip key={i} start={e.start_s} end={e.end_s} seek={seek} note={e.label ?? e.note} />)}
                {c.evidence.length > 12 && <span className="self-center text-xs text-muted">และอีก {c.evidence.length - 12} จุด</span>}</div></div>}
            {c.evidence.length === 0 && !(c.code === "C2" && result.topics.length > 0) && <p className="text-sm text-muted">เกณฑ์นี้ไม่มีจุดเวลาให้ดู ค่าที่วัดได้มาจากทั้งคลิป</p>}
          </div>
        </div>
      </motion.div>}
    </AnimatePresence>
  </motion.article>;
}


/** C2 in detail: each planned topic, how it was covered, the quote checked against the transcript and when it was
    first explained. Shown only when C2 was analysed, so a partial round never shows stored coverage labels. */
function TopicTable({ topics, seek }: { topics: Topic[]; seek: Seek }) {
  const rows = [...topics].sort((a, b) => a.order - b.order);
  return <div className="overflow-x-auto rounded-xl bg-white shadow-card">
    <table className="w-full text-left text-sm" aria-label="หัวข้อตามแผน">
      <caption className="px-4 pt-3 text-left text-xs font-semibold text-muted">หัวข้อตามแผน {rows.length} หัวข้อ</caption>
      <thead><tr className="text-xs text-muted"><th scope="col" className="px-4 py-2 font-medium">หัวข้อ</th><th scope="col" className="px-2 py-2 font-medium">ผล</th><th scope="col" className="px-4 py-2 font-medium">พูดครั้งแรก</th></tr></thead>
      <tbody>{rows.map((t) => <tr key={t.id} className="border-t border-line align-top">
        <th scope="row" className="px-4 py-2.5 font-medium">{t.order}. {t.title}
          {t.evidence_quote && <span className="mt-0.5 block text-xs font-normal text-muted">“{t.evidence_quote}”</span>}</th>
        <td className="whitespace-nowrap px-2 py-2.5"><span className={cn("rounded-full px-2 py-0.5 text-xs font-semibold", t.coverage === "clear" ? "bg-brand-50 text-brand" : t.coverage === "brief" ? "bg-surface text-ink" : "text-muted ring-1 ring-inset ring-line")}>{COVERAGE_LABEL[t.coverage]}</span></td>
        <td className="px-4 py-2.5">{t.first_mention_s != null ? <TimeChip start={t.first_mention_s} seek={seek} /> : <span className="text-xs text-faint">–</span>}</td>
      </tr>)}</tbody>
    </table>
  </div>;
}

function Val({ k, v, strong }: { k: string; v: number; strong?: boolean }) {
  const [label, unit] = VALUE_LABEL[k] ?? [k, ""];
  return <div className="flex items-baseline justify-between gap-3 text-sm"><dt className="text-muted">{label}</dt>
    <dd className={cn("whitespace-nowrap tabular-nums", strong && "text-lg font-bold")}>{strong ? v.toFixed(Number.isInteger(v) ? 0 : Math.min(2, String(v).split(".")[1]?.length ?? 1)) : v}{unit.startsWith("%") ? "" : " "}<span className="text-xs font-normal text-muted">{unit}</span></dd></div>;
}

/** A measured value for a sentence: a dash when it is missing, never "null". */
const num = (v: number | null | undefined) => (v == null ? "–" : String(v));

/** The criterion's picture, or null when there is nothing to draw (no topics, config not loaded, no target).
    A plain function, not a component, so the card can tell "nothing" apart and give the text the full width. */
function cardViz(c: Criterion, result: Result, seek: Seek, meta: CriteriaMeta): ReactNode {
  const d = clipLength(result);
  switch (c.code) {
    case "C1": return result.topics.length ? <OrderFlow topics={result.topics} /> : null;
    case "C2": return result.topics.length ? <CoverageDonut topics={result.topics} size={104} /> : null;
    case "S1": { const band = meta.S1?.levels?.["4"]?.syllables_per_s as [number, number] | undefined; return band ? <SpeedRuler value={c.values.syllables_per_s ?? 0} band={band} /> : null; }
    case "S2": case "S3": return <div><MomentStrip evidence={c.evidence} duration={d} onSeek={seek ?? undefined} />
      <p className="mt-1.5 text-xs text-muted">{c.code === "S2" ? `${num(c.values.long_pauses_per_min)} ครั้ง/นาที · นานสุด ${num(c.values.max_pause_s)} วินาที` : `${num(c.values.fillers_per_min)} ครั้ง/นาที จากบทถอดเสียง`}{seek && c.evidence.length > 0 ? " · กดแถบเพื่อดูช่วงนั้น" : ""}</p></div>;
    case "N1": return <div><MomentStrip evidence={c.evidence} duration={d} onSeek={seek ?? undefined} />
      <p className="mt-1.5 text-xs text-muted">ช่วงมือนิ่งต่อเนื่อง {num(c.values.long_still_per_min)} ครั้ง/นาที · นานสุด {num(c.values.max_still_s)} วินาที</p></div>;
    case "N2": return <HeadShare c={c} />;
    case "T1": return c.values.speech_span_s != null && result.target_duration_s ? <TimeGauge span={c.values.speech_span_s} target={result.target_duration_s} bands={t1Bands(meta)} className="max-w-[230px]" /> : null;
  }
}
