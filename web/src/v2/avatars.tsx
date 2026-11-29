/* Preset profile pictures (no uploads): six P'Pre colourways and four icon badges. The account stores only the
   id (PATCH /api/auth/me). Keep AVATARS in sync with api/app/auth.py AVATARS: same ids, same order. An unknown
   or empty id falls back to the first letter of the name, as before avatars existed. */
import { Lightbulb, Mic, Rocket, Star, type LucideIcon } from "lucide-react";
import { PPre, type Pose } from "./PPre";
import { cn } from "./ui";

type Preset =
  | { id: string; label: string; kind: "ppre"; color: string; bg: string; pose: Pose }
  | { id: string; label: string; kind: "icon"; Icon: LucideIcon; bg: string; fg: string };

const BRAND = "var(--color-brand)", LIME = "var(--color-lime)", NAVY = "var(--color-navy)";

export const AVATARS: readonly Preset[] = [
  { id: "ppre-blue-lime", label: "พี่พรีสีน้ำเงินบนพื้นเขียวมะนาว", kind: "ppre", color: BRAND, bg: "bg-lime", pose: "idle" },
  { id: "ppre-lime-blue", label: "พี่พรีสีเขียวมะนาวบนพื้นน้ำเงิน", kind: "ppre", color: LIME, bg: "bg-brand-gradient", pose: "wave" },
  { id: "ppre-navy-lime", label: "พี่พรีสีกรมท่าบนพื้นเขียวมะนาว", kind: "ppre", color: NAVY, bg: "bg-lime-300", pose: "nod" },
  { id: "ppre-white-blue", label: "พี่พรีสีขาวบนพื้นน้ำเงิน", kind: "ppre", color: "#ffffff", bg: "bg-brand-gradient", pose: "point" },
  { id: "ppre-lime-navy", label: "พี่พรีสีเขียวมะนาวบนพื้นกรมท่า", kind: "ppre", color: LIME, bg: "bg-navy-gradient", pose: "think" },
  { id: "ppre-blue-soft", label: "พี่พรีสีน้ำเงินบนพื้นฟ้าอ่อน", kind: "ppre", color: BRAND, bg: "bg-brand-100", pose: "idle" },
  { id: "mic", label: "ไมโครโฟน", kind: "icon", Icon: Mic, bg: "bg-brand-gradient", fg: "text-lime" },
  { id: "star", label: "ดาว", kind: "icon", Icon: Star, bg: "bg-navy-gradient", fg: "text-lime" },
  { id: "rocket", label: "จรวด", kind: "icon", Icon: Rocket, bg: "bg-brand-gradient", fg: "text-white" },
  { id: "bulb", label: "หลอดไฟ", kind: "icon", Icon: Lightbulb, bg: "bg-navy-gradient", fg: "text-white" },
];

export const avatarById = (id: string | null | undefined) => AVATARS.find((a) => a.id === id) ?? null;

/** The account picture: a preset when `avatar` is a known id, else the first letter of `name` on blue. */
export function Avatar({ name, avatar, size = 32, rounded = "full", className }: {
  name: string; avatar?: string | null; size?: number; rounded?: "full" | "2xl"; className?: string;
}) {
  const preset = avatarById(avatar);
  const box = cn("relative grid shrink-0 place-items-center overflow-hidden", rounded === "full" ? "rounded-full" : "rounded-2xl",
    preset?.bg ?? "bg-brand-gradient", className);
  const style = { width: size, height: size };
  if (!preset) return <span aria-hidden data-avatar="initial" className={cn(box, "font-bold text-white")} style={{ ...style, fontSize: size * 0.42 }}>
    {[...name.trim()][0]?.toUpperCase() ?? "G"}
  </span>;
  if (preset.kind === "icon") return <span aria-hidden data-avatar={preset.id} className={cn(box, preset.fg)} style={style}>
    <preset.Icon style={{ width: size * 0.5, height: size * 0.5 }} strokeWidth={2.25} />
  </span>;
  return <span aria-hidden data-avatar={preset.id} className={box} style={style}>
    <PPre size={size * 0.78} color={preset.color} pose={preset.pose} className="absolute -bottom-[6%] left-1/2 -translate-x-1/2" />
  </span>;
}
