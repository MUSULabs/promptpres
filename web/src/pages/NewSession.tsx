/* /new: set up a rehearsal (useNewSession). 1 what you present (a situation card: template time + draft topics, or
   none) and the target time -> the round is created;
   2 topics: draft from the report PDF, a template, or typed; check and confirm, or skip (C1/C2 then unanalyzable);
   then the video step. Beside it: the real presentation day with a suggested plan, and what makes a clip analysable.
   Files are checked before anything is sent, and every button that is off says why. */
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { AlertTriangle, ArrowDown, ArrowRight, ArrowUp, BookOpen, CalendarClock, Check, CheckCircle2, ClipboardList, Clock3, FileText, GraduationCap, Hand, Lightbulb, ListOrdered, Loader2, Minus, PencilLine, Plus, Rocket, ScanFace, SkipForward, SlidersHorizontal, Sun, Target, TrendingUp, Video, Volume2, X, type LucideIcon } from "lucide-react";
import { MAX_TARGET_MIN, useNewSession } from "@/useNewSession";
import { PDF_MAX_MB } from "@/presentation";
import { TEMPLATES } from "@/templates";
import { Button, Chip, cn } from "@/v2/ui";
import { Shell } from "@/v2/Shell";
import { ConfirmDialog, StatusStepper, ErrorPanel, HelpTip, PRACTICE_STEPS, roveKeys, useToast } from "@/v2/states";
import { StageLightsMini } from "@/v2/StageLights";
import { TopicEditor } from "@/v2/TopicEditor";
import { PREF, writePref } from "@/v2/prefs";
import { rehearsals, roundName, useSessions, useShellData } from "@/v2/sessions";
import { PATH } from "@/v2/paths";
import { daysUntil, isoDay, practicePlan, presentDay, thDate } from "@/v2/time";

/** What the student is presenting. A template card sets its time and drafts its topics; "pitch" sets 5 minutes only;
    "custom" leaves both to the student. Minutes and topic counts of template cards come from templates.ts. */
interface Situation { id: string; template?: string; icon: LucideIcon; title: string; use: string; minutes?: number; topics?: number }
const fromTemplate = (id: string, icon: LucideIcon, title: string, use: string): Situation => {
  const t = TEMPLATES.find((x) => x.id === id);
  return { id, template: id, icon, title, use, minutes: t?.minutes, topics: t?.topics.length };
};
const SITUATIONS: Situation[] = [
  fromTemplate("proposal", ClipboardList, "สอบเค้าโครงโครงงาน", "ใช้ตอนเสนอหัวข้อและแผนงานให้กรรมการก่อนเริ่มทำ"),
  fromTemplate("progress", TrendingUp, "สอบความก้าวหน้าโครงงาน", "ใช้ตอนรายงานงานที่ทำเสร็จแล้วระหว่างภาคเรียน"),
  fromTemplate("defense", GraduationCap, "สอบป้องกันโครงงาน", "ใช้ตอนสอบจบ นำเสนอผลงานฉบับสมบูรณ์"),
  fromTemplate("seminar", BookOpen, "สัมมนา / นำเสนอบทความ", "ใช้ตอนเล่าบทความวิจัยให้อาจารย์และเพื่อนฟัง"),
  { id: "pitch", icon: Rocket, title: "พิตช์ไอเดียสั้น", use: "ใช้ตอนขายไอเดียหรือแข่งขันที่ให้เวลาสั้น ๆ", minutes: 5 },
  { id: "custom", icon: SlidersHorizontal, title: "กำหนดเอง", use: "ใช้ตอนงานรูปแบบอื่น ตั้งเวลาและหัวข้อเองทั้งหมด" },
];

function checkPdf(f: File): { what: string; why: string; todo: string } | null {
  const mb = f.size / 1024 ** 2;
  if (!/\.pdf$/i.test(f.name) && f.type !== "application/pdf") return { what: `ไฟล์ "${f.name}" ไม่ใช่ PDF`, why: "ระบบอ่านหัวข้อได้จากไฟล์ PDF เท่านั้น", todo: "บันทึกรายงานหรือสไลด์เป็น PDF แล้วเลือกใหม่" };
  if (mb > PDF_MAX_MB) return { what: "ไฟล์ PDF ใหญ่เกินไป", why: `ไฟล์นี้ ${mb.toFixed(0)} MB แต่รับได้ไม่เกิน ${PDF_MAX_MB} MB`, todo: "ลบรูปที่ไม่จำเป็น หรือส่งเฉพาะบทที่มีหัวข้อนำเสนอ" };
  return null;
}

export default function NewSession() {
  const [params] = useSearchParams();
  const asked = Number(params.get("min"));
  const via = params.get("via") === "camera" || params.get("via") === "file" ? params.get("via") : null;
  const { minutes, setMinutes, validTarget, session, topics, setTopics, draft, busy, error, problems, template,
    start, resume, readPdf, addManualTopics, applyTemplate, goToVideo } = useNewSession(asked >= 1 && asked <= MAX_TARGET_MIN ? asked : 15);
  const topicsHeading = useRef<HTMLHeadingElement>(null);
  const pdfInput = useRef<HTMLInputElement>(null);
  const [pdfProblem, setPdfProblem] = useState<ReturnType<typeof checkPdf>>(null);
  const [skipping, setSkipping] = useState(false);
  // a card without a template ("pitch", "custom"); a template card is read back from the hook, so a declined
  // "replace topics?" question leaves the earlier template card selected
  const [picked, setPicked] = useState<string | null>(null);
  const chosen = template?.id ?? picked;
  const still = useReducedMotion();
  const [pulse, setPulse] = useState(0);
  const now = Number.isFinite(minutes) && minutes > 0 ? minutes : 0;
  // the newest round that was set up but not sent (the shell already loads this list: no extra request)
  const { rows } = useSessions();
  const unsent = useMemo(() => rehearsals(rows).find((r) => r.status === "created"), [rows]);

  useEffect(() => { if (session) topicsHeading.current?.focus(); }, [session]);

  function pick(s: Situation) {
    if (busy) return;
    applyTemplate(s.template ?? null);
    setPicked(s.template ? null : s.id);
    if (!s.template && s.minutes) setMinutes(s.minutes);
    if (s.minutes && s.minutes !== minutes) setPulse((n) => n + 1);   // the stepper lights up briefly: the time changed
  }
  /** − / + in half-minute steps, kept inside 1–MAX_TARGET_MIN; an empty field starts at 1. */
  function nudge(dir: 1 | -1) {
    const next = now ? (dir > 0 ? Math.floor(now * 2) + 1 : Math.ceil(now * 2) - 1) / 2 : 1;
    setMinutes(Math.min(MAX_TARGET_MIN, Math.max(1, next)));
  }
  const filled = topics?.filter((t) => t.title.trim()).length ?? 0;
  const confirmOff = busy ? "รอให้งานที่กำลังทำเสร็จก่อน" : !validTarget ? `ตั้งเวลาเป้าหมาย 1–${MAX_TARGET_MIN} นาทีก่อน` : problems.length ? problems.join(" · ") : null;

  return <Shell page="new" title="ซ้อมรอบใหม่" subtitle="ตั้งเวลาและหัวข้อ แล้วอัดหรืออัปโหลดคลิป">
    <div className="card mb-5 hidden p-5 md:block">
      <StatusStepper steps={PRACTICE_STEPS} current={0} busy={!!busy} className="mx-auto max-w-2xl" />
    </div>

    <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
      <div className="space-y-5 lg:col-span-7">
        {/* 1. what you present (a card sets the time and draft topics), then the time itself (Enter in the number field = next) */}
        <form className="card p-5 sm:p-6" noValidate onSubmit={(e) => { e.preventDefault(); if (!session) void start(); }}>
          <StepTitle n={1} icon={Target} title="เลือกงานและเวลาพูด" done={!!session} />

          <h3 id="situation-heading" className="mt-5 font-bold">คุณจะนำเสนออะไร</h3>
          <p className="mt-0.5 text-sm text-muted">เลือกแล้วระบบตั้งเวลาและร่างหัวข้อให้ แก้ต่อได้ทุกข้อ</p>
          <div role="radiogroup" aria-labelledby="situation-heading" className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2"
            onKeyDown={(e) => roveKeys(e, (i) => { if (!session) pick(SITUATIONS[i]); })}>
            {SITUATIONS.map((s, i) => { const on = chosen === s.id; const Icon = s.icon;
              return <button key={s.id} type="button" role="radio" aria-checked={on} data-rove tabIndex={(chosen ? on : i === 0) ? 0 : -1}
                aria-labelledby={`sit-${s.id}`} aria-describedby={`sit-${s.id}-use`} disabled={!!busy} onClick={() => pick(s)}
                className={cn("relative flex items-start gap-3 rounded-2xl p-3.5 text-left transition-colors disabled:opacity-60 lg:flex-col lg:gap-2.5",
                  on ? "bg-brand text-white shadow-card" : "bg-white ring-1 ring-inset ring-line hover:bg-brand-50/60 hover:ring-brand-200")}>
                <span className={cn("grid size-12 shrink-0 place-items-center rounded-xl", on ? "bg-white/15 text-lime" : "bg-brand-50 text-brand")}><Icon className="size-6" /></span>
                <span className="min-w-0 flex-1 pr-6 lg:pr-0">
                  <b id={`sit-${s.id}`} className="block leading-snug">{s.title}</b>
                  <span id={`sit-${s.id}-use`} className="block">
                    <span className={cn("mt-0.5 block text-xs", on ? "text-white/80" : "text-muted")}>{s.use}</span>
                    <span className="mt-2 flex flex-wrap gap-1.5">
                      <SituationChip on={on}><Clock3 />{s.minutes ? `${s.minutes} นาที` : "ตั้งเวลาเอง"}</SituationChip>
                      <SituationChip on={on}><ListOrdered />{s.topics ? `ร่าง ${s.topics} หัวข้อ` : "ใส่หัวข้อเอง"}</SituationChip>
                    </span>
                  </span>
                </span>
                {on && <span aria-hidden className="absolute right-3 top-3 grid size-6 place-items-center rounded-full bg-lime text-navy"><Check className="size-4" strokeWidth={3} /></span>}
              </button>; })}
          </div>
          {template?.note && <p className="mt-2 text-xs text-muted">{template.note}</p>}

          <div className="mt-6 border-t border-line pt-5">
            <div className="flex items-center gap-1">
              <h3 id="time-heading" className="font-bold">มีเวลาพูดกี่นาที</h3>
              <HelpTip label="เวลานี้ใช้ตรวจอะไร">ใช้ตรวจเกณฑ์ T1 (พูดตรงเวลา): ระบบเทียบช่วงที่คุณพูดจริงในคลิปกับเวลานี้</HelpTip>
            </div>
            <p className="mt-0.5 text-sm text-muted">เวลาที่อาจารย์หรือผู้จัดให้พูด ระบบจะเทียบกับเวลาที่คุณพูดจริง</p>
            <div role="group" aria-labelledby="time-heading" data-time-stepper className="relative isolate mt-3 flex w-fit max-w-full items-center gap-2 rounded-2xl bg-surface p-2">
              {pulse > 0 && !still && <motion.span key={pulse} aria-hidden initial={{ opacity: 1 }} animate={{ opacity: 0 }} transition={{ duration: 1.2, ease: "easeOut" }}
                className="pointer-events-none absolute inset-0 -z-10 rounded-2xl bg-lime-300 ring-2 ring-lime" />}
              <StepperButton label="ลดเวลาลงครึ่งนาที" off={busy ? "รอให้งานที่กำลังทำเสร็จก่อน" : now > 0 && now <= 1 ? "ตั้งได้สั้นสุด 1 นาที" : null} onClick={() => nudge(-1)}><Minus /></StepperButton>
              <span className="flex items-baseline gap-1.5">
                <input type="number" min={1} max={MAX_TARGET_MIN} step={0.5} value={now || ""} onChange={(e) => setMinutes(Number(e.target.value))}
                  aria-label="เวลาเป้าหมายในการนำเสนอ (นาที)" aria-invalid={!validTarget} aria-describedby="target-hint" disabled={!!busy}
                  className={cn("h-14 w-24 rounded-xl bg-white text-center text-4xl font-bold tabular-nums outline-none ring-1 ring-inset [appearance:textfield] focus:ring-2 [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none",
                    validTarget ? "ring-line focus:ring-brand" : "ring-navy focus:ring-navy")} />
                <span aria-hidden className="pr-1 font-semibold text-muted">นาที</span>
              </span>
              <StepperButton label="เพิ่มเวลาอีกครึ่งนาที" off={busy ? "รอให้งานที่กำลังทำเสร็จก่อน" : now >= MAX_TARGET_MIN ? `ตั้งได้ยาวสุด ${MAX_TARGET_MIN} นาที` : null} onClick={() => nudge(1)}><Plus /></StepperButton>
            </div>
            <p id="target-hint" className={cn("mt-2 flex items-center gap-1.5 text-xs", validTarget ? "text-faint" : "font-semibold text-ink")}>
              {validTarget ? `ปุ่ม − + ปรับทีละครึ่งนาที ตั้งได้ 1–${MAX_TARGET_MIN} นาที (คลิปยาวสุดที่ระบบวิเคราะห์ได้)`
                : <><AlertTriangle aria-hidden className="size-4 shrink-0" />กรุณาตั้งเวลา 1–{MAX_TARGET_MIN} นาที</>}</p>
          </div>

          {!session && error && <ErrorPanel className="mt-3" what="สร้างรอบซ้อมไม่สำเร็จ" why={error} todo="ลองกดอีกครั้ง" />}
          {/* on phones the next button stays above the bottom menu while the cards scroll by */}
          {!session && <div className="sticky bottom-[68px] z-10 -mx-5 mt-5 border-t border-line bg-white/95 px-5 py-3 backdrop-blur-md sm:-mx-6 sm:px-6 lg:static lg:mx-0 lg:border-0 lg:bg-transparent lg:p-0 lg:backdrop-blur-none">
            <Button type="submit" size="lg" className="w-full sm:w-auto" disabled={!!busy || !validTarget} title={!validTarget ? `ตั้งเวลา 1–${MAX_TARGET_MIN} นาทีก่อน` : undefined}>
              {busy === "start" ? <><Loader2 className="animate-spin" />กำลังสร้างรอบ…</> : <>ไปตั้งหัวข้อ <ArrowRight /></>}</Button>
          </div>}
          {!session && unsent && <div className="mt-3 flex flex-wrap items-center gap-x-2 text-sm text-muted" data-unsent>
            <span>{roundName(unsent)} ตั้งค่าไว้แล้วแต่ยังไม่ได้ส่งวิดีโอ</span>
            <button type="button" disabled={!!busy} onClick={() => void resume(unsent.session_id)} className="min-h-11 font-semibold text-brand hover:underline disabled:opacity-50">ทำรอบนั้นต่อ</button>
          </div>}
          {session && <p className="mt-3 flex items-center gap-1.5 text-xs text-muted"><CheckCircle2 className="size-4 text-brand" />สร้างรอบซ้อมแล้ว เปลี่ยนงานหรือเวลาได้จนกว่าจะไปขั้นวิดีโอ</p>}
        </form>

        {/* 2. topics */}
        {session ? <section className="card p-5 sm:p-6" aria-labelledby="topics-heading">
          <h2 ref={topicsHeading} id="topics-heading" tabIndex={-1} className="flex items-center gap-3 text-lg font-bold outline-none">
            <StepBadge n={2} icon={ListOrdered} on={filled >= session.topic_limits.min} />หัวข้อที่จะนำเสนอ
          </h2>
          <p className="mt-1 text-sm text-muted">หัวข้อที่ยืนยันใช้วัดลำดับและความครอบคลุม (C1, C2) ถ้าข้าม สองเกณฑ์นี้จะขึ้น "วิเคราะห์ไม่ได้"</p>
          {session.pdf_enabled && !draft && <label className={cn("mt-4 flex w-full cursor-pointer items-center gap-4 rounded-2xl border-2 border-dashed border-brand-200 bg-brand-50/40 p-5 text-left transition-colors hover:border-brand hover:bg-brand-50 focus-within:border-brand focus-within:ring-2 focus-within:ring-brand-300", busy && "pointer-events-none opacity-60")}>
            <input ref={pdfInput} type="file" accept="application/pdf,.pdf" className="sr-only" aria-label="เลือก PDF รายงานหรือสไลด์โครงงาน" aria-describedby="pdf-help" disabled={!!busy}
              onChange={(e) => { const f = e.currentTarget.files?.[0]; e.currentTarget.value = ""; if (!f) return; const bad = checkPdf(f); setPdfProblem(bad); if (!bad) void readPdf(f); }} />
            <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-white text-brand shadow-card">{busy === "pdf" ? <Loader2 className="size-5 animate-spin" /> : <FileText className="size-5" />}</span>
            <span><b className="block">{busy === "pdf" ? "กำลังสกัดหัวข้อจาก PDF…" : "เลือก PDF รายงานหรือสไลด์โครงงาน"}</b><span id="pdf-help" className="text-sm text-muted">{busy === "pdf" ? "ใช้เวลาราว 5–15 วินาที" : `ไม่เกิน ${PDF_MAX_MB} MB · ระบบเสนอรายการหัวข้อให้แก้ไขก่อนยืนยัน`}</span></span>
          </label>}
          {draft && <FileRow name={draft.pdfName} meta="ร่างหัวข้อจาก PDF แล้ว" />}
          {pdfProblem && <ErrorPanel className="mt-3" what={pdfProblem.what} why={pdfProblem.why} todo={pdfProblem.todo} actions={<Button size="sm" variant="soft" onClick={() => pdfInput.current?.click()}>เลือกไฟล์ใหม่</Button>} />}
          {error && <ErrorPanel className="mt-3" what={busy === null && !topics && session.pdf_enabled ? "ทำต่อไม่สำเร็จ" : "บันทึกไม่สำเร็จ"} why={error} todo="ลองอีกครั้ง หรือพิมพ์หัวข้อเอง" />}

          {!topics && <div className="mt-4 flex flex-wrap gap-2">
            <Button variant={session.pdf_enabled ? "soft" : "primary"} disabled={!!busy} onClick={addManualTopics}><PencilLine />เพิ่มหัวข้อเอง</Button>
            <Button variant="ghost" disabled={!!busy || !validTarget} title={!validTarget ? `ตั้งเวลาเป้าหมาย 1–${MAX_TARGET_MIN} นาทีก่อน` : undefined} onClick={() => setSkipping(true)}><SkipForward />ข้ามหัวข้อ</Button>
          </div>}
          {topics && <>
            <p className="mt-4 text-sm text-muted">
              {draft ? "ร่างจาก PDF โดยแบบจำลองภาษา ตรวจและแก้ให้ตรงกับที่จะพูดจริง" : template ? `ร่างจากแม่แบบ "${template.label}" แก้ให้ตรงกับที่จะพูดจริง` : "พิมพ์หัวข้อตามลำดับที่ตั้งใจจะพูด"}
              {" "}เรียงด้วยปุ่ม <ArrowUp aria-label="ขึ้น" className="inline size-4 align-[-3px] text-brand" /> <ArrowDown aria-label="ลง" className="inline size-4 align-[-3px] text-brand" /> (ลำดับนี้ใช้ตรวจเกณฑ์ C1)
            </p>
            {draft?.note && <ErrorPanel tone="info" className="mt-3" what={draft.note} />}
            <TopicEditor topics={topics} limits={session.topic_limits} onChange={setTopics} disabled={!!busy} />
            {problems.length > 0 && <p className="mt-3 flex items-start gap-1.5 text-sm font-semibold text-ink" role="status"><AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />{problems.join(" · ")}</p>}
            <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-line pt-5">
              <Button size="lg" disabled={!!confirmOff} title={confirmOff ?? undefined} onClick={() => void goToVideo(topics, via)}>
                {busy === "confirm" ? <><Loader2 className="animate-spin" />กำลังบันทึก…</> : <>ยืนยันหัวข้อ แล้วไปขั้นวิดีโอ<ArrowRight /></>}</Button>
              <Button variant="ghost" disabled={!!busy || !validTarget} onClick={() => setSkipping(true)}><SkipForward />ข้ามหัวข้อ</Button>
              {confirmOff && !busy && <p className="w-full text-xs text-muted">ยังกดยืนยันไม่ได้: {confirmOff}</p>}
            </div>
          </>}
        </section> : <section className="card p-5 opacity-70 sm:p-6" aria-label="หัวข้อที่จะนำเสนอ (ขั้นถัดไป)">
          <StepTitle n={2} icon={ListOrdered} title="หัวข้อที่จะพูด" />
          <p className="mt-1 text-sm text-muted">ตั้งเวลาแล้วกด "ไปตั้งหัวข้อ" เพื่อใส่ PDF หรือพิมพ์หัวข้อ</p>
        </section>}

        <section className="card p-5 opacity-70 sm:p-6" aria-label="ส่งคลิปซ้อม (ขั้นถัดไป)">
          <StepTitle n={3} icon={Video} title="อัดหรืออัปโหลดคลิป" />
          <p className="mt-1 text-sm text-muted">หลังยืนยันหรือข้ามหัวข้อ จะไปหน้าเวทีจำลอง อัดจากกล้องหรือเลือกไฟล์วิดีโอได้</p>
        </section>
      </div>

      <div className="space-y-5 lg:col-span-5">
        <DayCard />
        <section className="card p-6">
          <p className="flex items-center gap-2 font-bold"><Lightbulb className="size-5 text-brand" />ก่อนอัด เช็ก 4 ข้อนี้</p>
          <p className="mt-1 text-sm text-muted">ถ้าระบบมองไม่เห็นหรือไม่ได้ยิน เกณฑ์นั้นจะขึ้น "วิเคราะห์ไม่ได้"</p>
          <ul className="mt-4 space-y-2.5 text-sm">
            {([[ScanFace, "เห็นใบหน้าเกือบตลอดคลิป"], [Hand, "เห็นมือในกล้องเกือบตลอดคลิป"], [Sun, "ห้องสว่าง ไม่ย้อนแสง"], [Volume2, "เงียบพอ ปิดพัดลมหรือแอร์ที่ดัง"]] as const).map(([I, t]) =>
              <li key={t} className="flex items-center gap-3 rounded-xl bg-surface px-3 py-2.5"><span className="grid size-8 place-items-center rounded-lg bg-brand-50 text-brand"><I className="size-4" /></span>{t}</li>)}
          </ul>
          <Link to={PATH.film} className="mt-2 inline-flex min-h-6 items-center text-sm font-semibold text-brand hover:underline">วิธีตั้งกล้องแบบละเอียด<ArrowRight aria-hidden className="ml-1 inline size-3.5 align-[-2px]" /></Link>
        </section>
        <p className="text-center text-xs text-faint">คลิปยาวสุด {MAX_TARGET_MIN} นาที · ระบบไม่วัดอารมณ์ การสบตา หรือความหมายของท่ามือ</p>
      </div>
    </div>

    <ConfirmDialog open={skipping} onClose={() => setSkipping(false)} title="ข้ามการยืนยันหัวข้อหรือไม่?" confirmLabel="ข้ามและไปขั้นวิดีโอ" onConfirm={() => void goToVideo(null, via)}>
      ถ้าข้าม ระบบจะแสดง "วิเคราะห์ไม่ได้" ในเกณฑ์เนื้อหา C1 และ C2 เกณฑ์อื่นวิเคราะห์ตามปกติ
    </ConfirmDialog>
  </Shell>;
}

/** The real presentation day (kept in this browser): countdown, suggested rehearsal days, stage lights. */
function DayCard() {
  const toast = useToast();
  const { stage } = useShellData();
  const [day, setDay] = useState(() => presentDay());
  const now = useMemo(() => new Date(), []);
  const left = day ? daysUntil(day, now) : null;
  const plan = useMemo(() => (day ? practicePlan(day, now) : []), [day, now]);
  const change = (v: string) => {
    if (!v) { setDay(null); writePref(PREF.presentDay, null); return; }
    const d = new Date(`${v}T09:00:00+07:00`);
    if (Number.isNaN(d.getTime())) return;
    setDay(d); writePref(PREF.presentDay, v);
    toast(`ตั้งวันพรีเซนต์เป็น ${thDate(d, { day: "numeric", month: "long" })} แล้ว`);
  };
  return <section id="day" className="relative scroll-mt-24 overflow-hidden rounded-panel bg-navy p-6 text-white shadow-lift">
    <div aria-hidden className="absolute -right-16 -top-20 size-56 rounded-full bg-brand/50 blur-3xl" />
    <div className="relative flex items-center justify-between gap-3">
      <Chip tone="glass"><CalendarClock />วันพรีเซนต์จริง</Chip>
      {stage && <StageLightsMini lights={stage.lights} atRisk={stage.atRisk} dark />}
    </div>
    {left == null ? <p className="relative mt-4 text-lg font-semibold">ตั้งวันขึ้นเวทีจริง แล้วระบบจะแนะนำวันซ้อมให้</p>
      : <div className="relative mt-4 flex items-end gap-3">
        <motion.p key={left} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="text-7xl font-bold leading-none tabular-nums text-lime">{Math.max(0, left)}</motion.p>
        <p className="pb-1.5 text-lg font-semibold">{left > 0 ? "วันก่อนขึ้นเวทีจริง" : left === 0 ? "วันนี้คือวันจริง!" : "วันนั้นผ่านไปแล้ว"}</p>
      </div>}
    <div className="relative mt-4 flex flex-wrap items-center gap-2 text-sm text-white/75">
      <label className="flex flex-wrap items-center gap-2">วันที่
        <input type="date" value={day ? isoDay(day) : ""} min={isoDay(now)} onChange={(e) => change(e.target.value)}
          className="h-11 rounded-xl bg-white/10 px-3 font-semibold text-white outline-none ring-1 ring-inset ring-white/20 [color-scheme:dark] focus:ring-lime" />
      </label>
      {day && <button type="button" onClick={() => change("")} className="inline-flex min-h-11 items-center gap-1 rounded-full px-3 text-xs text-white/60 hover:bg-white/10 hover:text-white"><X className="size-3.5" />ล้างวัน</button>}
      <HelpTip dark label="วันพรีเซนต์เก็บไว้ที่ไหน">เก็บไว้ในเบราว์เซอร์นี้เท่านั้น ไม่ส่งไปที่เซิร์ฟเวอร์</HelpTip>
    </div>
    {plan.length > 0 && <>
      <p className="relative mt-6 text-sm font-semibold">แผนซ้อมที่แนะนำ {plan.length} รอบ</p>
      <ol className="relative mt-3 space-y-2">
        {plan.map((d, i) => { const today = daysUntil(d, now) === 0;
          return <li key={d.toISOString()} className={cn("flex items-center gap-3 rounded-xl px-3 py-2.5", today ? "bg-lime text-navy" : "bg-white/[0.07]")}>
            <span className={cn("grid size-7 place-items-center rounded-full text-xs font-bold", today ? "bg-navy text-lime" : "bg-white/15")}>{i + 1}</span>
            <span className="flex-1 text-sm font-semibold">{thDate(d, { weekday: "short", day: "numeric", month: "short" })}</span>
            <span className={cn("text-xs", today ? "font-bold" : "text-white/60")}>{today ? "วันนี้" : `อีก ${daysUntil(d, now)} วัน`}</span>
          </li>; })}
      </ol>
      <p className="relative mt-3 text-xs text-white/55">เว้นราว 3 วันต่อรอบ รอบสุดท้ายก่อนวันจริง 1 วัน ซ้อมตามแผนนี้ไฟเวทีจะติดทุกสัปดาห์</p>
    </>}
  </section>;
}

function StepTitle({ n, icon, title, done }: { n: number; icon: LucideIcon; title: string; done?: boolean }) {
  return <h2 className="flex items-center gap-3 text-lg font-bold"><StepBadge n={n} icon={icon} on={done} done={done} />{title}</h2>;
}

/** Step icon in a soft tile with its number in the corner; filled brand once the step is done or ready. */
function StepBadge({ n, icon: Icon, on, done }: { n: number; icon: LucideIcon; on?: boolean; done?: boolean }) {
  return <>
    <span aria-hidden className={cn("relative grid size-10 shrink-0 place-items-center rounded-xl", on ? "bg-brand text-white" : "bg-brand-50 text-brand")}>
      {done ? <CheckCircle2 className="size-5" /> : <Icon className="size-5" />}
      <span className="absolute -bottom-1 -right-1 grid size-5 place-items-center rounded-full bg-white text-[11px] font-bold text-brand ring-1 ring-line">{n}</span>
    </span>
    <span className="sr-only">ขั้นที่ {n} </span>
  </>;
}

function SituationChip({ on, children }: { on: boolean; children: ReactNode }) {
  return <span className={cn("inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold [&_svg]:size-3.5", on ? "bg-white/15 text-white" : "bg-surface text-muted")}>{children}</span>;
}

/** − or + of the time stepper. When it is off, the reason is in its name and tooltip. */
function StepperButton({ label, off, onClick, children }: { label: string; off: string | null; onClick: () => void; children: ReactNode }) {
  return <button type="button" onClick={onClick} disabled={!!off} aria-label={off ? `${label} (${off})` : label} title={off ?? label}
    className="grid size-12 shrink-0 place-items-center rounded-xl bg-white text-brand shadow-card transition-colors hover:bg-brand-50 disabled:text-faint disabled:opacity-50 disabled:shadow-none [&_svg]:size-5">{children}</button>;
}

function FileRow({ name, meta, icon = <FileText /> }: { name: string; meta: string; icon?: ReactNode }) {
  return <div className="mt-4 flex items-center gap-4 rounded-2xl bg-lime-200/50 p-4">
    <span className="grid size-11 place-items-center rounded-xl bg-white text-brand [&_svg]:size-5">{icon}</span>
    <span className="min-w-0 flex-1"><b className="block truncate">{name}</b><span className="text-sm text-muted">{meta}</span></span>
  </div>;
}
