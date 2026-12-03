/* Frame for public reading pages (privacy, about, help, how we measure): light header with the logo, a short navy
   hero, then the page as ONE article card with numbered sections. The table of contents is a numbered list on the
   left from lg up, and a sticky sideways chip row under the header below lg. Navy footer links every page. */
import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import { ArrowLeft, CalendarClock, Hash, Link2, ListOrdered, Menu, X, type LucideIcon } from "lucide-react";
import { Button, cn, Logo } from "./ui";
import { useAuth } from "@/auth";
import { PATH } from "./paths";

/** Where "home" is for this visitor: "/" is the dashboard once they can use the app, else the landing page. */
export function useHome() {
  const { state } = useAuth();
  const inside = !!state && (!!state.user || !state.required);
  return inside ? { to: PATH.home, back: "กลับหน้าหลัก", cta: "ไปหน้าหลัก", ctaTo: PATH.home } : { to: PATH.home, back: "กลับหน้าแรก", cta: "เริ่มใช้งานฟรี", ctaTo: PATH.login };
}

export const SITE_LINKS = [
  { to: PATH.about, label: "เกี่ยวกับ" },
  { to: PATH.how, label: "เราวัดผลอย่างไร" },
  { to: PATH.help, label: "ช่วยเหลือ" },
  { to: PATH.privacy, label: "ความเป็นส่วนตัว" },
];

export interface Section {
  id: string; title: string; body: ReactNode;
  /** lucide icon on the table-of-contents item and the section eyebrow */ icon?: LucideIcon;
  /** shorter label for the table of contents when the title is long */ short?: string;
}

export function SiteHeader() {
  const [open, setOpen] = useState(false);
  const home = useHome();
  return <header className="sticky top-0 z-30 border-b border-line/70 bg-white/85 backdrop-blur-md">
    <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
      <Link to={home.to} aria-label="PromptPre's หน้าแรก"><Logo className="h-7" /></Link>
      <nav className="hidden items-center gap-1 md:flex">
        {SITE_LINKS.map((l) => <NavLink key={l.to} to={l.to} className={({ isActive }) => cn("rounded-full px-3.5 py-2 text-sm font-medium transition-colors", isActive ? "bg-brand-50 text-brand" : "text-muted hover:text-ink")}>{l.label}</NavLink>)}
      </nav>
      <div className="flex items-center gap-2">
        <Button asChild size="sm" variant="primary" className="hidden sm:inline-flex"><Link to={home.ctaTo}>{home.cta}</Link></Button>
        <button type="button" onClick={() => setOpen(!open)} aria-label="เมนู" aria-expanded={open} className="grid size-10 place-items-center rounded-full bg-surface md:hidden">{open ? <X className="size-5" /> : <Menu className="size-5" />}</button>
      </div>
    </div>
    {open && <nav className="border-t border-line bg-white px-4 py-3 md:hidden">
      {SITE_LINKS.map((l) => <NavLink key={l.to} to={l.to} onClick={() => setOpen(false)} className={({ isActive }) => cn("block rounded-xl px-3 py-2.5 font-medium", isActive ? "bg-brand-50 text-brand" : "text-ink")}>{l.label}</NavLink>)}
      <Button asChild className="mt-2 w-full"><Link to={home.ctaTo}>{home.cta}</Link></Button>
    </nav>}
  </header>;
}

export function SiteFooter() {
  return <footer className="bg-navy text-white">
    <div className="mx-auto grid grid-cols-1 max-w-6xl gap-8 px-4 py-12 sm:px-6 md:grid-cols-[1.5fr_1fr_1fr]">
      <div>
        <Logo dark className="h-8" />
        <p className="mt-3 max-w-sm text-sm text-white/65">ระบบวิเคราะห์พฤติกรรมการซ้อมนำเสนอ โครงงานวิทยาการคอมพิวเตอร์ มหาวิทยาลัยพะเยา</p>
      </div>
      <div>
        <p className="text-sm font-semibold text-lime">เว็บไซต์</p>
        <ul className="mt-3 space-y-1 text-sm text-white/75">{SITE_LINKS.map((l) => <li key={l.to}><Link to={l.to} className="inline-flex min-h-6 items-center hover:text-white">{l.label}</Link></li>)}</ul>
      </div>
      <div>
        <p className="text-sm font-semibold text-lime">ใช้งาน</p>
        <ul className="mt-3 space-y-1 text-sm text-white/75">
          <li><Link to={PATH.login} className="inline-flex min-h-6 items-center hover:text-white">เข้าสู่ระบบ / สมัคร</Link></li>
          <li><Link to={PATH.new} className="inline-flex min-h-6 items-center hover:text-white">ซ้อมรอบใหม่</Link></li>
          <li><Link to={PATH.contact} className="inline-flex min-h-6 items-center hover:text-white">แจ้งปัญหา</Link></li>
        </ul>
      </div>
    </div>
    <p className="border-t border-white/10 px-4 py-5 text-center text-xs text-white/60">© 2569 PromptPre's · ไม่มีคะแนนรวม ไม่มีเกรด · ระดับที่ระบบวัดได้ ไม่ใช่การตัดสินตัวคุณ</p>
  </footer>;
}

const stillMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Scroll so section `id` sits under the sticky header (its scroll-margin-top gives the offset), keep the address
    in step without a router navigation, and move keyboard focus to the section heading. Smooth only when the
    visitor allows motion. */
function goToSection(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  el.scrollIntoView({ behavior: stillMotion() ? "auto" : "smooth", block: "start" });
  window.history.replaceState(window.history.state, "", `#${id}`);
  el.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
}

/** The section being read: the last one whose top has passed a line under the header (the chip row adds height
    below lg). At the very bottom the last section wins, since a short last section never reaches the line. */
function useActiveSection(ids: string[]) {
  const [active, setActive] = useState(ids[0]);
  const hold = useRef(0);
  const key = ids.join();
  useEffect(() => {
    let raf = 0;
    const measure = () => {
      raf = 0;
      if (Date.now() < hold.current) return;
      const line = window.innerWidth >= 1024 ? 140 : 180;
      let current = ids[0];
      for (const id of ids) { const el = document.getElementById(id); if (el && el.getBoundingClientRect().top <= line) current = id; }
      if (window.scrollY > 0 && window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) {
        const last = document.getElementById(ids[ids.length - 1]);
        if (last && last.getBoundingClientRect().top < window.innerHeight) current = ids[ids.length - 1];
      }
      setActive(current);
    };
    const schedule = () => { if (!raf) raf = requestAnimationFrame(measure); };
    measure();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => { window.removeEventListener("scroll", schedule); window.removeEventListener("resize", schedule); cancelAnimationFrame(raf); };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  /** a picked section stays highlighted while the page glides to it */
  const pick = (id: string) => { hold.current = Date.now() + 900; setActive(id); };
  return [active, pick] as const;
}

const num = (i: number) => String(i + 1).padStart(2, "0");

export function ContentPage({ eyebrow, title, intro, updated, sections, aside, notice, icon: PageIcon, art, children }: {
  eyebrow: string; title: ReactNode; intro?: ReactNode; updated?: string; sections: Section[];
  /** short facts under the table of contents (lg up) or after the article (below lg) */ aside?: ReactNode;
  /** shown above the article, e.g. a part of the page that failed to load */ notice?: ReactNode;
  /** page icon on the right of the hero from md up */ icon?: LucideIcon;
  /** replaces the page icon in the hero, e.g. a small P'Pre */ art?: ReactNode;
  /** after the article, e.g. a call to action */ children?: ReactNode;
}) {
  const home = useHome();
  const [active, pick] = useActiveSection(sections.map((s) => s.id));
  const chipRow = useRef<HTMLDivElement>(null);

  // keep the active chip in view inside the sideways row (moves the row only, never the page)
  useEffect(() => {
    const row = chipRow.current, chip = row?.querySelector<HTMLElement>(`[data-toc="${active}"]`);
    if (!row || !chip || row.offsetParent === null) return;
    row.scrollTo({ left: chip.offsetLeft - (row.clientWidth - chip.offsetWidth) / 2, behavior: stillMotion() ? "auto" : "smooth" });
  }, [active]);

  const go = (e: MouseEvent<HTMLAnchorElement>, id: string) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault(); pick(id); goToSection(id);
  };

  return <div className="min-h-dvh bg-surface">
    <SiteHeader />
    <main id="main-content" tabIndex={-1} className="outline-none">
      <section className="relative overflow-hidden bg-navy-gradient text-white">
        <div aria-hidden className="grid-lines pointer-events-none absolute inset-0 [mask-image:linear-gradient(to_bottom,black,transparent)]" />
        <div className="relative mx-auto flex max-w-6xl items-center justify-between gap-10 px-4 pb-10 pt-5 sm:px-6 sm:pb-12 sm:pt-7">
          <div className="min-w-0 max-w-3xl">
            <Link to={home.to} className="-ml-1 inline-flex min-h-11 items-center gap-1.5 rounded-full px-1 text-sm text-white/70 hover:text-white"><ArrowLeft className="size-4" />{home.back}</Link>
            <p className="mt-3 text-sm font-semibold text-lime">{eyebrow}</p>
            <h1 className="mt-2 text-3xl font-bold leading-tight sm:text-[2.6rem]">{title}</h1>
            {intro && <div className="mt-4 max-w-2xl text-white/75 sm:text-lg">{intro}</div>}
            {updated && <p className="mt-4 flex items-start gap-1.5 text-xs text-white/60"><CalendarClock className="mt-px size-3.5 shrink-0" />ปรับปรุงล่าสุด {updated}</p>}
          </div>
          {(art || PageIcon) && <div aria-hidden className="hidden shrink-0 md:block">
            {art ?? (PageIcon && <span className="grid size-28 rotate-3 place-items-center rounded-[28px] bg-white/[0.07] ring-1 ring-inset ring-white/15">
              <span className="grid size-16 -rotate-3 place-items-center rounded-2xl bg-lime text-navy"><PageIcon className="size-8" /></span>
            </span>)}
          </div>}
        </div>
      </section>

      {/* table of contents below lg: a sticky sideways chip row under the header */}
      <nav aria-label="สารบัญ" data-toc-chips className="sticky top-16 z-20 border-b border-line/70 bg-white/90 backdrop-blur-md lg:hidden">
        <div ref={chipRow} className="mx-auto flex max-w-6xl gap-2 overflow-x-auto px-4 py-2.5 [scrollbar-width:none] sm:px-6 [&::-webkit-scrollbar]:hidden">
          {sections.map((s) => { const on = active === s.id, Icon = s.icon;
            return <a key={s.id} href={`#${s.id}`} data-toc={s.id} onClick={(e) => go(e, s.id)} aria-current={on ? "location" : undefined}
              className={cn("inline-flex h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-3.5 text-sm font-medium transition-colors [&_svg]:size-4",
                on ? "bg-brand text-white" : "bg-surface text-muted ring-1 ring-inset ring-line hover:text-ink")}>
              {Icon && <Icon aria-hidden />}{s.short ?? s.title}
            </a>; })}
        </div>
      </nav>

      <div className="mx-auto mt-6 grid max-w-6xl grid-cols-1 gap-10 px-4 pb-20 sm:px-6 lg:mt-10 lg:grid-cols-[240px_minmax(0,1fr)] lg:gap-14">
        <nav aria-label="สารบัญ" data-toc-list className="hidden lg:block">
          <div className="sticky top-24">
            <p className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink"><ListOrdered className="size-4 text-brand" />ในหน้านี้</p>
            <ol className="border-l border-line">
              {sections.map((s, i) => { const on = active === s.id, Icon = s.icon;
                return <li key={s.id}>
                  <a href={`#${s.id}`} data-toc={s.id} onClick={(e) => go(e, s.id)} aria-current={on ? "location" : undefined}
                    className={cn("-ml-px flex items-start gap-2.5 border-l-2 py-2 pl-4 pr-2 text-sm leading-snug transition-colors",
                      on ? "border-brand font-semibold text-brand" : "border-transparent text-muted hover:border-brand-200 hover:text-ink")}>
                    <span className={cn("w-5 shrink-0 pt-px text-xs tabular-nums", on ? "text-brand" : "text-faint")}>{num(i)}</span>
                    {Icon && <Icon aria-hidden className="mt-px size-4 shrink-0" />}
                    <span className="min-w-0">{s.short ?? s.title}</span>
                  </a>
                </li>; })}
            </ol>
            {aside && <div className="mt-6 border-t border-line pt-5">{aside}</div>}
          </div>
        </nav>

        <div className="min-w-0 space-y-6">
          {notice && <div className="max-w-[72ch]">{notice}</div>}
          <article className="card max-w-[72ch] px-5 sm:px-10">
            {sections.map((s, i) => { const Icon = s.icon ?? Hash;
              return <section key={s.id} id={s.id} aria-labelledby={`${s.id}-title`} className="scroll-mt-32 border-t border-line py-10 first:border-t-0 lg:scroll-mt-24">
                <p className="flex items-center gap-2 text-sm font-semibold text-brand">
                  <span className="grid size-7 place-items-center rounded-lg bg-brand-50"><Icon aria-hidden className="size-4" /></span>
                  <span className="tabular-nums">{num(i)}</span>
                </p>
                <h2 id={`${s.id}-title`} tabIndex={-1} className="group mt-3 text-xl font-bold leading-snug text-ink sm:text-2xl">
                  {s.title}
                  <a href={`#${s.id}`} onClick={(e) => go(e, s.id)} aria-label={`ลิงก์ไปหัวข้อ ${s.title}`}
                    className="ml-1.5 inline-grid size-8 place-items-center rounded-lg align-middle text-faint opacity-0 transition-opacity hover:bg-brand-50 hover:text-brand focus-visible:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-70">
                    <Link2 className="size-4" />
                  </a>
                </h2>
                <div className="prose-v2 mt-4">{s.body}</div>
              </section>; })}
          </article>
          {children && <div className="max-w-[72ch]">{children}</div>}
          {aside && <div className="max-w-[72ch] rounded-card bg-white p-5 shadow-card lg:hidden">{aside}</div>}
        </div>
      </div>
    </main>
    <SiteFooter />
  </div>;
}

