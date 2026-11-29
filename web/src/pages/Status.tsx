/* 404 page for any unknown address, set as a backstage door: the door swings ajar under its lamp and P'Pre peeks
   out. Says what happened and offers a way back. Reduced motion: the door is already ajar. (Offline is handled
   where it happens: api.ts turns a dropped connection into Thai text, and the result and waiting pages reconnect.) */
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { ArrowLeft, Home } from "lucide-react";
import { Button, Logo } from "@/v2/ui";
import { PPre } from "@/v2/PPre";
import { useHome } from "@/v2/ContentPage";
import { PATH } from "@/v2/paths";

const k = { code: "404", title: "ไม่พบหน้านี้", body: "ประตูนี้พาไปหลังเวที แต่หน้าที่คุณหาไม่อยู่ตรงนี้ ลิงก์อาจพิมพ์ผิดหรือถูกย้ายไปแล้ว รอบซ้อมของคุณยังอยู่ครบ" } as const;

export default function StatusPage() {
  const home = useHome();
  return <main id="main-content" tabIndex={-1} className="bg-navy-gradient relative grid min-h-dvh place-items-center overflow-hidden px-4 py-16 text-white">
    <p aria-hidden className="text-outline pointer-events-none absolute inset-x-0 top-1/2 -translate-y-1/2 select-none whitespace-nowrap text-center text-[28vw] font-bold leading-none opacity-60 sm:text-[22vw]">{k.code}</p>
    <div className="relative max-w-lg text-center">
      <Link to={home.to} aria-label="PromptPre's หน้าแรก"><Logo dark className="mx-auto h-8" /></Link>
      <BackstageDoor />
      <h1 className="mt-6 text-3xl font-bold sm:text-4xl">{k.title}</h1>
      <p className="mt-3 text-white/70">{k.body}</p>
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        <Button asChild variant="lime" size="lg"><Link to={home.to}><Home />{home.back}</Link></Button>
        <Button variant="outlineLight" size="lg" onClick={() => window.history.back()}><ArrowLeft />ย้อนกลับ</Button>
      </div>
      <p className="mt-8 text-sm text-white/50">ยังติดอยู่? <Link to={PATH.contact} className="font-semibold text-lime hover:underline">แจ้งปัญหาให้ทีม</Link></p>
    </div>
  </main>;
}

/** A stage door ajar under a lamp, a lime light spilling from the gap, P'Pre peeking round the edge. */
function BackstageDoor() {
  const still = useReducedMotion();
  return <div aria-hidden className="relative mx-auto mt-10 h-60 w-48 [perspective:700px]">
    <span className="absolute left-1/2 top-0 size-3 -translate-x-1/2 rounded-full bg-lime shadow-[0_0_24px_8px_rgb(212_245_60/0.55)]" />
    <span className="absolute left-1/2 top-5 -translate-x-1/2 rounded-md bg-lime px-3 py-1 text-xs font-bold tracking-[0.25em] text-navy">BACKSTAGE</span>
    <div className="absolute inset-x-0 bottom-0 top-14 overflow-hidden rounded-t-[1.75rem] bg-navy-950 ring-4 ring-white/15">
      {/* light from the room behind */}
      <div className="absolute inset-y-0 left-0 w-1/2 bg-gradient-to-r from-lime/35 to-transparent" />
      <motion.div className="absolute bottom-0 left-[-12%]" initial={still ? false : { x: -50, opacity: 0 }} animate={{ x: 0, opacity: 1 }} transition={{ delay: 0.9, type: "spring", stiffness: 200, damping: 18 }}>
        <PPre pose="wave" size={120} color="white" />
      </motion.div>
      {/* the door itself, hinged on the right */}
      <motion.div className="absolute inset-y-0 right-0 w-[82%] origin-right rounded-tr-[1.5rem] bg-brand shadow-[inset_0_0_0_6px_rgb(255_255_255/0.08)]"
        initial={still ? false : { rotateY: 0 }} animate={{ rotateY: -32 }} transition={{ delay: 0.3, duration: 0.9, ease: [0.3, 0.7, 0.2, 1] }}>
        <span className="absolute left-3 top-1/2 size-3 rounded-full bg-lime" />
        <span className="absolute inset-x-5 top-6 h-14 rounded-xl border-2 border-white/15" />
        <span className="absolute inset-x-5 bottom-6 top-24 rounded-xl border-2 border-white/15" />
      </motion.div>
    </div>
  </div>;
}
