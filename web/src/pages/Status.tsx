/* 404 page for any unknown address: says what happened and offers a way back. (Offline is handled where it
   happens: api.ts turns a dropped connection into Thai text, and the result and waiting pages reconnect.) */
import { Link } from "react-router-dom";
import { ArrowLeft, Home } from "lucide-react";
import { Button, Logo } from "@/v2/ui";
import { PPre } from "@/v2/PPre";
import { useHome } from "@/v2/ContentPage";
import { PATH } from "@/v2/paths";

const k = { code: "404", title: "ไม่พบหน้านี้", body: "ลิงก์อาจพิมพ์ผิด หรือหน้านี้ถูกย้ายไปแล้ว รอบซ้อมของคุณยังอยู่ครบ", pose: "think" } as const;

export default function StatusPage() {
  const home = useHome();
  return <main id="main-content" tabIndex={-1} className="bg-navy-gradient relative grid min-h-dvh place-items-center overflow-hidden px-4 py-16 text-white">
    <p aria-hidden className="text-outline pointer-events-none absolute inset-x-0 top-1/2 -translate-y-1/2 select-none whitespace-nowrap text-center text-[28vw] font-bold leading-none opacity-60 sm:text-[22vw]">{k.code}</p>
    <div className="relative max-w-lg text-center">
      <Link to={home.to} aria-label="PromptPre's หน้าแรก"><Logo dark className="mx-auto h-8" /></Link>
      <PPre pose={k.pose} size={140} color="white" className="mx-auto mt-10" />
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
