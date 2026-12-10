/* /settings: account (name and preset picture for members and Guests, password for members; saved in the account
   through PATCH /api/auth/me and POST /api/auth/password), practice goal, presentation day, sound, replay the tour,
   my data. Things the system cannot do yet (change email, download or delete my data) say so plainly, with the way
   to ask the team instead. Goal, day and sound are kept in this browser. */
import { useEffect, useId, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, CalendarClock, Check, Database, Download, Info, KeyRound, LogOut, Map, Pencil, Target, Trash2, UserRound, Volume2 } from "lucide-react";
import { useAccount, useAuth } from "@/auth";
import { ApiError, api } from "@/api";
import { Button, Chip, cn } from "@/v2/ui";
import { Shell } from "@/v2/Shell";
import { roveKeys, useToast } from "@/v2/states";
import { Avatar, AVATARS } from "@/v2/avatars";
import { PREF, usePref } from "@/v2/prefs";
import { countsAsPractice } from "@/v2/streak";
import { rehearsals, useSessions } from "@/v2/sessions";
import { PATH } from "@/v2/paths";
import { isoDay, thDate } from "@/v2/time";

const NOT_YET = "ยังไม่เปิดในรุ่นนี้ ขอผ่านทีมได้ที่หน้าแจ้งปัญหา";

export default function Settings() {
  const toast = useToast();
  const { user, isGuest } = useAccount();
  const { rows, error } = useSessions();
  const rounds = useMemo(() => rehearsals(rows).filter(countsAsPractice).length, [rows]);
  const [goal, setGoal] = usePref(PREF.weeklyGoal, "1");
  const [sound, setSound] = usePref(PREF.sound, "on");
  const [day, setDay] = usePref(PREF.presentDay, "");

  return <Shell page="settings" title="ตั้งค่า" subtitle="บัญชี เป้าหมาย และข้อมูลของคุณ">
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
      <div className="space-y-5 lg:col-span-7">
        <Block Icon={UserRound} title="บัญชี">
          <AccountCard />
          {isGuest && <div className="mt-4 rounded-2xl bg-lime-200/50 p-4 text-sm">
            <b>สมัครสมาชิกเพื่อเก็บวิดีโอนานขึ้น</b>
            <p className="mt-0.5 text-muted">Guest เก็บวิดีโอ 7 วัน สมาชิก 30 วัน สมัครจากเบราว์เซอร์นี้ รอบซ้อมที่มีอยู่จะย้ายเข้าบัญชีใหม่ทั้งหมด</p>
            <Button asChild size="sm" className="mt-3"><Link to={PATH.register}>สมัครสมาชิก</Link></Button>
          </div>}
        </Block>

        <Block Icon={Target} title="เป้าการซ้อม">
          <p className="text-sm text-muted">อยากซ้อมกี่รอบต่อสัปดาห์ (ไฟเวทีติดเมื่อซ้อมอย่างน้อย 1 รอบ เป้านี้แสดงบนการ์ดไฟเวทีหน้าหลักให้ติดตามตัวเอง)</p>
          <div className="mt-3 grid grid-cols-3 gap-1.5 rounded-xl bg-surface p-1" role="group" aria-label="เป้าต่อสัปดาห์">
            {["1", "2", "3"].map((g) => <button key={g} type="button" aria-pressed={goal === g} onClick={() => { setGoal(g); toast(`ตั้งเป้า ${g} รอบต่อสัปดาห์แล้ว`); }}
              className={cn("min-h-11 rounded-lg text-sm font-semibold", goal === g ? "bg-white text-brand shadow-card" : "text-muted hover:text-ink")}>{g} รอบ</button>)}
          </div>
          <label className="mt-5 flex flex-wrap items-center gap-3 text-sm">
            <CalendarClock className="size-5 text-brand" /><span className="font-medium">วันพรีเซนต์จริง</span>
            <input type="date" value={day} min={isoDay(new Date())} onChange={(e) => { setDay(e.target.value); if (e.target.value) toast(`ตั้งวันพรีเซนต์เป็น ${thDate(`${e.target.value}T09:00:00+07:00`, { day: "numeric", month: "long" })} แล้ว`); }}
              className="h-11 rounded-xl bg-surface px-3 font-semibold outline-none ring-1 ring-inset ring-line focus:ring-2 focus:ring-brand" />
          </label>
          <p className="mt-2 text-xs text-faint">เป้าและวันพรีเซนต์เก็บไว้ในเบราว์เซอร์นี้เท่านั้น</p>
        </Block>

        <Block Icon={Volume2} title="เสียงและการแนะนำ">
          <Toggle label="เสียงคลิกตอนไฟเวทีติด" note="เสียงเบา ๆ ตอนเปิดผล" on={sound === "on"} onChange={(v) => setSound(v ? "on" : "off")} />
          <p className="mt-4 rounded-xl bg-surface p-3 text-xs text-muted">ภาพเคลื่อนไหวจะลดลงเองถ้าเครื่องของคุณเปิด "ลดการเคลื่อนไหว" ไว้ในการตั้งค่าระบบ ฉากเปิดผลกดข้ามได้เสมอ</p>
          <Button asChild variant="soft" className="mt-4"><Link to={PATH.tour}><Map />ดูทัวร์แนะนำอีกครั้ง</Link></Button>
        </Block>
      </div>

      <div className="space-y-5 lg:col-span-5">
        <Block Icon={Database} title="ข้อมูลของฉัน">
          <ul className="space-y-2 text-sm">
            {[["รอบซ้อมที่ส่งแล้ว", rows ? `${rounds} รอบ` : error ? "โหลดไม่สำเร็จ" : "…"], ["ระยะเวลาเก็บวิดีโอ", isGuest || !user ? "7 วัน (Guest)" : "30 วัน (สมาชิก)"], ["ความละเอียดที่เก็บ", "ย่อเหลือ ≤480p"]].map(([k, v]) =>
              <li key={k} className="flex justify-between gap-3 rounded-xl bg-surface px-3 py-2.5"><span className="text-muted">{k}</span><b className="text-right">{v}</b></li>)}
          </ul>
          <p className="mt-3 text-xs text-muted">อ่านรายละเอียดว่าเก็บอะไร ส่งอะไรให้ AI ได้ที่ <Link to={PATH.privacy} className="font-semibold text-brand hover:underline">นโยบายความเป็นส่วนตัว</Link></p>
          <div className="mt-5 grid gap-2">
            <Button variant="soft" disabled title={NOT_YET} aria-describedby="data-not-yet"><Download />ดาวน์โหลดข้อมูลของฉัน</Button>
            <Button variant="white" disabled title={NOT_YET} aria-describedby="data-not-yet" className="ring-1 ring-inset ring-line"><Trash2 />ลบข้อมูลทั้งหมด</Button>
          </div>
          <p id="data-not-yet" className="mt-2 text-xs text-muted">ดาวน์โหลดและลบข้อมูลเอง{NOT_YET} <Link to={PATH.contact} className="font-semibold text-brand hover:underline">ไปหน้าแจ้งปัญหา</Link></p>
        </Block>
        {user && <Button variant="ghost" className="w-full justify-start text-muted" asChild><Link to={PATH.logout}><LogOut />ออกจากระบบ</Link></Button>}
      </div>
    </div>
  </Shell>;
}

const FIELD = "h-11 w-full rounded-xl bg-white px-3 outline-none ring-1 ring-inset ring-line focus:ring-2 focus:ring-brand";

/** Who I am: picture, name, kind of account. "แก้ไขโปรไฟล์" opens the name + picture form in place;
    members also get "เปลี่ยนรหัสผ่าน". Email is shown but cannot be changed in this version. */
function AccountCard() {
  const { user, name, isGuest, avatar } = useAccount();
  const [open, setOpen] = useState<"profile" | "password" | null>(null);
  const editBtn = useRef<HTMLButtonElement>(null);
  const passBtn = useRef<HTMLButtonElement>(null);
  const kind = !user ? "โหมดทดลองในเครื่อง" : isGuest ? "Guest (ทดลองใช้)" : "สมาชิก";
  // A backend with the account routes (30 Nov 2026) always sends `avatar` (null = none picked). The dev preview
  // shares the live backend, which may not have them yet: then the forms stay hidden instead of failing on save.
  const canEdit = !!user && "avatar" in user;
  // Focus goes back to the button that opened the form once React has drawn it again. Saving closes the form
  // after an await, so a requestAnimationFrame could run before that render on a slow machine and find no button.
  const back = useRef<"profile" | "password" | null>(null);
  const close = (from: "profile" | "password") => { back.current = from; setOpen(null); };
  useEffect(() => {
    if (open !== null || !back.current) return;
    (back.current === "profile" ? editBtn : passBtn).current?.focus();
    back.current = null;
  }, [open]);
  return <>
    <div className="flex flex-wrap items-center gap-4">
      <Avatar name={name} avatar={avatar} size={56} rounded="2xl" />
      <div className="min-w-0 flex-1"><p className="truncate font-semibold">{name}</p>
        <div className="mt-1 flex flex-wrap items-center gap-2"><Chip tone="soft">{kind}</Chip>{user && !isGuest && <span className="truncate text-sm text-muted">{user.email}</span>}</div></div>
      {canEdit && open !== "profile" && <Button ref={editBtn} variant="soft" size="sm" onClick={() => setOpen("profile")}><Pencil />แก้ไขโปรไฟล์</Button>}
    </div>
    {user && !canEdit && <p className="mt-4 flex items-start gap-2 rounded-xl bg-surface p-3 text-xs text-muted" data-account-soon><Info className="mt-0.5 size-4 shrink-0 text-brand" />การแก้ชื่อ รูปโปรไฟล์ และรหัสผ่าน จะเปิดให้ใช้เมื่อระบบหลังบ้านอัปเดตเป็นรุ่นล่าสุด</p>}
    {canEdit && open === "profile" && <ProfileForm onDone={() => close("profile")} />}
    {user && !isGuest && <p className="mt-4 flex items-start gap-2 rounded-xl bg-surface p-3 text-xs text-muted"><Info className="mt-0.5 size-4 shrink-0 text-brand" />อีเมลที่ใช้เข้าสู่ระบบยังเปลี่ยนเองไม่ได้ในรุ่นนี้ ถ้าจำเป็นต้องเปลี่ยน แจ้งทีมได้ที่หน้าแจ้งปัญหา</p>}
    {canEdit && !isGuest && (open === "password" ? <PasswordForm onDone={() => close("password")} />
      : <Button ref={passBtn} variant="ghost" size="sm" className="mt-3 text-muted" onClick={() => setOpen("password")}><KeyRound />เปลี่ยนรหัสผ่าน</Button>)}
  </>;
}

function ProfileForm({ onDone }: { onDone: () => void }) {
  const { name, avatar } = useAccount();
  const { refresh } = useAuth();
  const toast = useToast();
  const id = useId();
  const options = useMemo(() => [null, ...AVATARS.map((a) => a.id)], []);
  const [pick, setPick] = useState<string | null>(options.includes(avatar) ? avatar : null);
  const [draft, setDraft] = useState(name);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const grid = useRef<HTMLDivElement>(null);
  useEffect(() => { grid.current?.querySelector<HTMLElement>("[aria-checked=true]")?.focus(); }, []);
  const label = (o: string | null) => o === null ? "ตัวอักษรแรกของชื่อ" : AVATARS.find((a) => a.id === o)?.label ?? o;
  async function save(e: FormEvent) {
    e.preventDefault();
    const clean = draft.trim();
    if (!clean) { setProblem("กรุณากรอกชื่อที่แสดง"); return; }
    setBusy(true); setProblem("");
    try {
      await api.updateMe({ display_name: clean, avatar: pick });
      await refresh();
      toast("บันทึกโปรไฟล์แล้ว");
      onDone();
    } catch (err) {
      setProblem(accountError(err, "บันทึกไม่สำเร็จ กรุณาลองใหม่"));
    } finally { setBusy(false); }
  }
  return <form onSubmit={save} className="mt-5 space-y-5 rounded-2xl bg-surface p-4" aria-label="แก้ไขโปรไฟล์" data-profile-form>
    <div>
      <p id={`${id}-pic`} className="text-sm font-semibold">รูปโปรไฟล์</p>
      <p className="text-xs text-muted">เลือกจากชุดที่มีให้ ใช้ปุ่มลูกศรเลื่อนเลือกได้</p>
      <div ref={grid} role="radiogroup" aria-labelledby={`${id}-pic`} onKeyDown={(e) => roveKeys(e, (i) => setPick(options[i]))}
        className="mt-3 grid grid-cols-4 gap-2 sm:grid-cols-6">
        {options.map((o) => {
          const on = pick === o;
          return <button key={o ?? "initial"} type="button" role="radio" aria-checked={on} aria-label={label(o)} title={label(o)} data-rove
            tabIndex={on ? 0 : -1} onClick={() => setPick(o)}
            className={cn("relative grid aspect-square place-items-center rounded-2xl bg-white outline-none transition-shadow focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2",
              on ? "shadow-card ring-2 ring-brand" : "ring-1 ring-line hover:shadow-card")}>
            <Avatar name={draft || name} avatar={o} size={44} />
            {on && <span className="absolute -right-1 -top-1 grid size-5 place-items-center rounded-full bg-brand text-white"><Check className="size-3" strokeWidth={3} /></span>}
          </button>;
        })}
      </div>
    </div>
    <label className="block text-sm">
      <span className="font-semibold">ชื่อที่แสดง</span>
      <input value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={80} required autoComplete="nickname" className={cn(FIELD, "mt-1.5")} />
    </label>
    {problem && <p role="alert" className="flex items-start gap-2 rounded-xl bg-white p-3 text-sm font-medium ring-1 ring-inset ring-brand-100"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-brand" />{problem}</p>}
    <div className="flex flex-wrap gap-2">
      <Button type="submit" disabled={busy}>{busy ? "กำลังบันทึก…" : "บันทึก"}</Button>
      <Button type="button" variant="ghost" onClick={onDone} disabled={busy}>ยกเลิก</Button>
    </div>
  </form>;
}

function PasswordForm({ onDone }: { onDone: () => void }) {
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const first = useRef<HTMLInputElement>(null);
  useEffect(() => { first.current?.focus(); }, []);
  async function save(e: FormEvent) {
    e.preventDefault();
    if (next.length < 8) { setProblem("รหัสผ่านใหม่ต้องยาวอย่างน้อย 8 ตัวอักษร"); return; }
    if (next !== again) { setProblem("รหัสผ่านใหม่สองช่องไม่ตรงกัน"); return; }
    setBusy(true); setProblem("");
    try {
      await api.changePassword(current, next);
      toast("เปลี่ยนรหัสผ่านแล้ว อุปกรณ์อื่นต้องเข้าสู่ระบบใหม่");
      onDone();
    } catch (err) {
      setProblem(accountError(err, "เปลี่ยนรหัสผ่านไม่สำเร็จ กรุณาลองใหม่"));
    } finally { setBusy(false); }
  }
  const field = (text: string, value: string, set: (v: string) => void, auto: string, ref?: typeof first) =>
    <label className="block text-sm"><span className="font-semibold">{text}</span>
      <input ref={ref} type="password" value={value} onChange={(e) => set(e.target.value)} required maxLength={128} autoComplete={auto} className={cn(FIELD, "mt-1.5")} /></label>;
  return <form onSubmit={save} className="mt-4 space-y-4 rounded-2xl bg-surface p-4" aria-label="เปลี่ยนรหัสผ่าน">
    <p className="flex items-center gap-2 text-sm font-semibold"><KeyRound className="size-4 text-brand" />เปลี่ยนรหัสผ่าน</p>
    {field("รหัสผ่านปัจจุบัน", current, setCurrent, "current-password", first)}
    {field("รหัสผ่านใหม่ (อย่างน้อย 8 ตัวอักษร)", next, setNext, "new-password")}
    {field("พิมพ์รหัสผ่านใหม่อีกครั้ง", again, setAgain, "new-password")}
    <p className="text-xs text-muted">เบราว์เซอร์นี้ยังเข้าสู่ระบบอยู่ อุปกรณ์อื่นที่เข้าบัญชีนี้ไว้จะต้องเข้าสู่ระบบใหม่</p>
    {problem && <p role="alert" className="flex items-start gap-2 rounded-xl bg-white p-3 text-sm font-medium ring-1 ring-inset ring-brand-100"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-brand" />{problem}</p>}
    <div className="flex flex-wrap gap-2">
      <Button type="submit" disabled={busy}>{busy ? "กำลังบันทึก…" : "เปลี่ยนรหัสผ่าน"}</Button>
      <Button type="button" variant="ghost" onClick={onDone} disabled={busy}>ยกเลิก</Button>
    </div>
  </form>;
}

function Block({ Icon, title, children }: { Icon: typeof UserRound; title: string; children: ReactNode }) {
  return <section className="card p-6">
    <h2 className="mb-4 flex items-center gap-2.5 text-lg font-bold"><span className="grid size-9 place-items-center rounded-xl bg-brand-50 text-brand"><Icon className="size-[18px]" /></span>{title}</h2>
    {children}
  </section>;
}

function Toggle({ label, note, on, onChange }: { label: string; note?: string; on: boolean; onChange: (v: boolean) => void }) {
  return <label className="flex cursor-pointer items-center justify-between gap-4">
    <span><b className="block text-sm">{label}</b>{note && <span className="text-xs text-muted">{note}</span>}</span>
    <button type="button" role="switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)} className={cn("relative h-7 w-12 shrink-0 rounded-full transition-colors", on ? "bg-brand" : "bg-line")}>
      <span className={cn("absolute top-1 size-5 rounded-full bg-white shadow transition-[left]", on ? "left-6" : "left-1")} />
    </button>
  </label>;
}

/** The account routes are new (30 Nov 2026). Until the backend that serves this page has them, the server answers
    404/405: say so plainly instead of showing the server's English text. */
function accountError(err: unknown, fallback: string): string {
  if (err instanceof ApiError && (err.status === 404 || err.status === 405)) return "เซิร์ฟเวอร์ยังไม่รองรับการแก้ไขบัญชีในรุ่นนี้ ระบบหลังบ้านกำลังจะอัปเดต ลองใหม่ภายหลัง";
  return err instanceof Error ? err.message : fallback;
}
