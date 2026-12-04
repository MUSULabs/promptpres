import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { AnimatePresence, motion, useReducedMotion, type TargetAndTransition, type Transition } from "motion/react";
import { cn } from "./ui";

/* P'Pre, the PromptPre's mascot. The body (torso, feet, face cut-outs) is the brand SVG in web/design/mascot/
   (same paths, viewBox 408×400). The arms are drawn here as two rounded strokes (upper arm, forearm) that start at a
   shoulder point well inside the body and turn around it, so the joint stays covered in every pose and every frame
   (owner, 4 Dec 2026: the old separate arm shapes turned around a point on the body's edge and came off the shoulder).
   Faces are cut out with a mask, as in the brand files; props are lime with a navy outline so they read on a white,
   blue or lime body. */

const TORSO = "M146 110 148 58C148 30 165 16 193 16h6c26 0 41 14 41 41l2 46 33-17c21-12 40-7 55 9 16 17 16 40-3 58l-47 46 37 48c17 19 14 43-2 60-14 15-32 16-48 8l-27-13v31c0 21-14 32-42 32-25 0-42-12-42-33v-33l-36 16c-21 11-42 7-56-7-14-14-15-34 0-55l34-52-34-20c-29-17-32-43-15-66 19-25 38-35 63-24Z";
const FEET = "M133 288l55-12-32 99c-3 12-16 13-42 13-19 0-31-2-31-13 0-14 15-23 39-23ZM193 277l46 10 6 63c22-2 37 6 38 22 1 13-11 15-36 15-22 0-38-1-40-12Z";
const FEET_GAP = "M182 283q7-7 13-2l15 109h-58Z";
const SMILE = "M180 195c14 2 31 1 46-2 5-1 7 2 6 7-3 21-15 37-30 37-15 0-26-13-30-31-2-8 1-12 8-11Z";
const GRIN = "M176 190c18 3 37 2 54-3 5-1 8 2 7 8-3 26-17 45-35 45-18 0-31-17-34-41-1-7 2-10 8-9Z";
const EYES = [[169.5, 157, 16.5, 27], [230, 154, 15.5, 26.5]] as const;

/* ---------- Arms ---------- */

const SHOULDER = { left: [128, 205], right: [250, 200] } as const;   // both inside the torso, 30 units from its edge
const UPPER = 56, FORE = 46, THICK = 30;                              // lengths and thickness in SVG units

export type Hand = "fist" | "thumb" | "point" | "open";
export type Prop = "mic" | "stopwatch" | "trophy" | "flag" | "magnifier" | "clicker";
export type Face = "smile" | "grin" | "o" | "wink" | "happy" | "focus" | "worried";
export type Pose = "idle" | "wave" | "celebrate" | "think" | "nod" | "point" | "cover" | "present" | "speak" | "timing" | "cheer" | "inspect";

/** One arm: upper arm at angle `a` (degrees, 0 = right, 90 = down), forearm `bend` degrees further, a hand, maybe a
 *  prop. `from` moves the shoulder (still inside the body). `swing` turns the whole arm at the shoulder, `flex` the
 *  forearm at the elbow (both rotate values, looped). */
interface Arm { a: number; bend: number; hand: Hand; hold?: Prop; tilt?: number; from?: readonly [number, number]; swing?: number[]; flex?: number[]; dur?: number }
interface PoseSpec { left: Arm; right: Arm; face: Face; gaze?: { x: number; y: number }; figure?: TargetAndTransition; body?: TargetAndTransition; hideArms?: boolean }

const LOOP = { repeat: Infinity, ease: "easeInOut" } as const;
const bob = (d = 4.2, y = 5): TargetAndTransition => ({ y: [0, -y, 0], transition: { duration: d, ...LOOP } });
const jump: TargetAndTransition = { y: [0, -18, 0, -8, 0], rotate: [0, -2, 0, 2, 0], transition: { duration: 1.6, ...LOOP } };
const DOWN_L: Arm = { a: 175, bend: -35, hand: "fist" };               // hangs out to the left, below the upper lobe
const DOWN_R: Arm = { a: 5, bend: 45, hand: "fist" };                  // hangs out to the right
// The right hand sits in the open space between the two right lobes, so it never sinks into the body; what it holds
// may overlap the body (a lime prop reads against it).
const SIDE_R = (hand: Hand, hold?: Prop, tilt?: number, swing?: number[]): Arm => ({ a: 15, bend: -15, hand, hold, tilt, swing, dur: 2.6 });
const UP_L: Arm = { a: 215, bend: 25, hand: "open", from: [112, 168], swing: [0, -10, 0], dur: 0.8 };   // from inside the upper-left lobe
const UP_R = (hand: Hand, hold?: Prop): Arm => ({ a: -45, bend: -22, hand, hold, from: [276, 150], swing: [0, 9, 0], dur: 0.8 });

const POSES: Record<Pose, PoseSpec> = {
  idle: { left: DOWN_L, right: SIDE_R("thumb"), face: "smile", figure: bob() },
  nod: { left: DOWN_L, right: SIDE_R("thumb"), face: "smile", body: { rotate: [0, 3, 0, 3, 0], transition: { duration: 1.8, ...LOOP, repeatDelay: 1.4 } } },
  wave: { left: DOWN_L, right: { a: -35, bend: -45, hand: "open", from: [276, 150], flex: [0, -22, 6, -22, 0], dur: 1.8 }, face: "grin", figure: bob(3, 4) },
  celebrate: { left: UP_L, right: UP_R("open"), face: "happy", figure: jump },
  think: { left: DOWN_L, right: DOWN_R, face: "o", gaze: { x: 5, y: -10 }, figure: bob(4, 3), body: { rotate: [-2, 2, -2], transition: { duration: 4, ...LOOP } } },
  point: { left: DOWN_L, right: { a: -5, bend: 0, hand: "point", swing: [0, -4, 0], dur: 1.6 }, face: "smile", gaze: { x: 6, y: 0 }, figure: bob(3.6, 3) },
  cover: { left: DOWN_L, right: DOWN_R, face: "smile", hideArms: true },
  present: { left: DOWN_L, right: { a: -5, bend: 0, hand: "fist", hold: "clicker", tilt: 55, swing: [0, -5, 0], dur: 2.2 }, face: "grin", gaze: { x: 7, y: -6 }, figure: bob(3.6, 3) },
  speak: { left: DOWN_L, right: SIDE_R("fist", "mic", -38, [0, -4, 0]), face: "grin", gaze: { x: 2, y: 3 }, figure: bob(3.2, 3) },
  timing: { left: DOWN_L, right: SIDE_R("fist", "stopwatch", -8), face: "focus", gaze: { x: 7, y: -4 }, figure: bob(4, 3) },
  cheer: { left: UP_L, right: UP_R("fist", "trophy"), face: "happy", figure: jump },
  inspect: { left: DOWN_L, right: SIDE_R("fist", "magnifier", -12, [0, 5, 0]), face: "focus", gaze: { x: 7, y: -5 }, figure: bob(4, 3) },
};

/** Elbow and hand of an arm in its resting pose (before any looped motion). */
export function armPoints(arm: Arm, side: "left" | "right") {
  const [sx, sy] = arm.from ?? SHOULDER[side];
  const rad = (d: number) => (d * Math.PI) / 180;
  const ex = sx + UPPER * Math.cos(rad(arm.a)), ey = sy + UPPER * Math.sin(rad(arm.a));
  const fa = arm.a + arm.bend;
  return { sx, sy, ex, ey, hx: ex + FORE * Math.cos(rad(fa)), hy: ey + FORE * Math.sin(rad(fa)), fa };
}

const pivot = (x: number, y: number) => ({ transformBox: "view-box" as const, transformOrigin: `${x}px ${y}px` });

function ArmShape({ arm, side, color, still, propOverride }: { arm: Arm; side: "left" | "right"; color: string; still: boolean; propOverride?: Prop }) {
  const { sx, sy, ex, ey, hx, hy, fa } = armPoints(arm, side);
  const t = (k: number[] | undefined): TargetAndTransition => (still || !k ? {} : { rotate: k, transition: { duration: arm.dur ?? 2, ...LOOP, repeatDelay: arm.flex ? 1.2 : 0 } });
  const hold = arm.hold && propOverride && arm.hold !== propOverride && (arm.hold === "trophy" || arm.hold === "flag") ? propOverride : arm.hold;
  return <motion.g data-arm={side} data-shoulder={`${sx} ${sy}`} animate={t(arm.swing)} style={pivot(sx, sy)}>
    <line x1={sx} y1={sy} x2={ex} y2={ey} stroke={color} strokeWidth={THICK} strokeLinecap="round" />
    <motion.g animate={t(arm.flex)} style={pivot(ex, ey)}>
      <line x1={ex} y1={ey} x2={hx} y2={hy} stroke={color} strokeWidth={THICK} strokeLinecap="round" />
      <g data-hand transform={`translate(${hx} ${hy})`}>
        {hold && <g data-prop={hold} transform={`rotate(${arm.tilt ?? 0})`}><PropArt kind={hold} still={still} /></g>}
        <HandArt hand={arm.hand} angle={fa} color={color} />
      </g>
    </motion.g>
  </motion.g>;
}

/** A hand at the origin. `angle` = forearm direction, for the pointing finger. */
function HandArt({ hand, angle, color }: { hand: Hand; angle: number; color: string }) {
  const rad = (angle * Math.PI) / 180;
  return <g fill={color} stroke={color} strokeLinecap="round">
    <circle r={hand === "open" ? 20 : 18} stroke="none" />
    {hand === "thumb" && <line x1={-3} y1={-6} x2={-5} y2={-31} strokeWidth={14} />}
    {hand === "point" && <line x1={0} y1={0} x2={30 * Math.cos(rad)} y2={30 * Math.sin(rad)} strokeWidth={13} />}
    {hand === "open" && [-40, 0, 40].map((d) => { const r = rad - Math.PI / 2 + (d * Math.PI) / 180 + Math.PI / 2;
      return <line key={d} x1={0} y1={0} x2={24 * Math.cos(r)} y2={24 * Math.sin(r)} strokeWidth={11} />; })}
  </g>;
}

/* ---------- Props (drawn upright, the grip at the origin = the hand) ---------- */

const INK = "var(--color-navy)", LIME = "var(--color-lime)";
const line = { stroke: INK, strokeWidth: 5, strokeLinejoin: "round" as const, strokeLinecap: "round" as const };

function PropArt({ kind, still }: { kind: Prop; still: boolean }) {
  switch (kind) {
    case "mic": return <g {...line}>
      <rect x={-9} y={-34} width={18} height={56} rx={9} fill={INK} />
      <circle cy={-50} r={22} fill={LIME} />
      <path d="M-14 -56h28M-16 -46h32M-10 -65h20" fill="none" strokeWidth={3.5} />
    </g>;
    case "stopwatch": return <g {...line}>
      <rect x={-7} y={-96} width={14} height={12} rx={3} fill={INK} />
      <circle cy={-56} r={32} fill={LIME} />
      <circle cy={-56} r={22} fill="white" strokeWidth={3} />
      <motion.line x1={0} y1={-56} x2={0} y2={-72} strokeWidth={4.5} animate={still ? {} : { rotate: 360 }}
        transition={{ duration: 6, repeat: Infinity, ease: "linear" }} style={{ transformBox: "fill-box", transformOrigin: "50% 100%" }} />
      <circle cy={-56} r={3.5} fill={INK} stroke="none" />
    </g>;
    case "trophy": return <g {...line}>
      <path d="M-24 -78c-20 0-22 26 0 28M24 -78c20 0 22 26 0 28" fill="none" strokeWidth={6} />
      <path d="M-28 -92h56c0 34-12 50-28 50s-28-16-28-50Z" fill={LIME} />
      <rect x={-6} y={-42} width={12} height={18} fill={LIME} />
      <rect x={-22} y={-26} width={44} height={14} rx={4} fill={INK} />
    </g>;
    case "flag": return <g {...line}>
      <line x1={0} y1={26} x2={0} y2={-118} strokeWidth={7} />
      <path d="M3 -116c20-8 38 6 62-2v38c-24 8-42-6-62 2Z" fill={LIME} />
    </g>;
    case "magnifier": return <g {...line}>
      <line x1={0} y1={22} x2={0} y2={-30} strokeWidth={12} />
      <circle cy={-60} r={30} fill="rgb(255 255 255 / 0.35)" stroke={INK} strokeWidth={14} />
      <circle cy={-60} r={30} fill="none" stroke={LIME} strokeWidth={8} />
    </g>;
    case "clicker": return <g {...line}>
      <rect x={-14} y={-54} width={28} height={70} rx={11} fill={INK} />
      <circle cy={-34} r={8} fill={LIME} stroke="none" />
      <path d="M0 -60v-22" stroke={LIME} strokeWidth={5} strokeDasharray="5 6" />
      <motion.circle cy={-94} r={9} fill={LIME} stroke="none" animate={still ? {} : { opacity: [1, 0.4, 1], scale: [1, 1.3, 1] }}
        transition={{ duration: 1.6, ...LOOP }} style={{ transformBox: "fill-box", transformOrigin: "center" }} />
    </g>;
  }
}

/* ---------- Faces (cut out of the body with the mask) ---------- */

function FaceCut({ face, blink, pupil, still }: { face: Face; blink: boolean; pupil: { x: number; y: number } | null; still: boolean }) {
  const eyeT: Transition = { duration: 0.09 };
  const arc = (cx: number, cy: number) => <path d={`M${cx - 17} ${cy + 6}Q${cx} ${cy - 18} ${cx + 17} ${cy + 6}`} fill="none" stroke="black" strokeWidth={11} strokeLinecap="round" />;
  const narrow = face === "focus" ? 0.78 : 1;
  const eye = (k: 0 | 1) => {
    const [cx, cy, rx, ry] = EYES[k];
    if (face === "happy" || (face === "wink" && k === 0)) return <g key={k}>{arc(cx, cy)}</g>;
    return <g key={k}>
      <motion.ellipse cx={cx} cy={cy} rx={rx} ry={ry} fill="black" initial={false} animate={{ scaleY: blink ? 0.12 : narrow }} transition={eyeT}
        style={{ transformBox: "fill-box", transformOrigin: "center" }} />
      {pupil && !blink && <motion.ellipse rx={8.5} ry={12.5 * narrow} fill="white" initial={false} animate={{ cx: cx + pupil.x, cy: cy + pupil.y * narrow }}
        transition={still ? { duration: 0 } : { type: "spring", stiffness: 260, damping: 22 }} />}
    </g>;
  };
  return <>
    {eye(0)}{eye(1)}
    {face === "worried" && <path d="M150 124l32-9M218 112l32 9" stroke="black" strokeWidth={9} strokeLinecap="round" />}
    {face === "smile" || face === "wink" ? <path d={SMILE} fill="black" />
      : face === "grin" || face === "happy" ? <path d={GRIN} fill="black" />
      : face === "o" ? <circle cx={201} cy={210} r={11} fill="black" />
      : face === "focus" ? <path d="M186 213h32" stroke="black" strokeWidth={10} strokeLinecap="round" />
      : <path d="M184 224q19-14 38 0" fill="none" stroke="black" strokeWidth={10} strokeLinecap="round" />}
  </>;
}

/** Raw shapes for drawing P'Pre outside React (the share-card canvas): body, face and the resting arms. */
export const PPRE_SHAPES = { TORSO, FEET, FEET_GAP, SMILE, EYES, THICK, ARMS: [armPoints(DOWN_L, "left"), armPoints(POSES.idle.right, "right")] };

export function PPre({ pose = "idle", size = 160, color = "var(--color-brand)", face, prop, say, sayTone = "white", saySide = "right", className, label, lookAt, peek }: {
  pose?: Pose; size?: number; color?: string; say?: ReactNode; sayTone?: "white" | "lime"; saySide?: "right" | "left" | "top"; className?: string; label?: string;
  /** another face than the pose's own */
  face?: Face;
  /** what a cheering P'Pre holds up: the trophy (default) or a flag */
  prop?: "trophy" | "flag";
  /** a point on screen (client px) the eyes turn towards, e.g. the mouse or the field being typed in */
  lookAt?: { x: number; y: number } | null;
  /** with pose "cover": hands slide down a little so P'Pre peeks (the password is shown) */
  peek?: boolean;
}) {
  const id = useId().replace(/:/g, "");
  const still = useReducedMotion() ?? false;
  const spec = POSES[pose];
  const shownFace = face ?? spec.face;
  const blink = useBlink(still);
  const box = useRef<HTMLDivElement>(null);
  const looked = usePupil(box, lookAt, size);
  const pupil = looked ?? spec.gaze ?? null;
  const cover = pose === "cover";
  const cheeks = shownFace === "happy" || shownFace === "grin";

  return <div ref={box} className={cn("relative inline-block", className)} style={{ width: size, height: size * 400 / 408 }} data-pose={pose} data-face={shownFace}>
    <motion.svg viewBox="0 0 408 400" width={size} height={size * 400 / 408} role={label ? "img" : undefined}
      aria-label={label} aria-hidden={label ? undefined : true} className="overflow-visible">
      <defs>
        <mask id={`ppre-${id}`} maskUnits="userSpaceOnUse" x="-60" y="-60" width="528" height="520">
          <rect x="-60" y="-60" width="528" height="520" fill="white" />
          <path d={FEET_GAP} fill="black" />
          <FaceCut face={shownFace} blink={blink} pupil={pupil} still={still} />
        </mask>
      </defs>
      <motion.g animate={still ? {} : spec.figure ?? {}} style={pivot(204, 390)}>
        <motion.g animate={still ? {} : spec.body ?? {}} style={pivot(204, 330)}>
          <g mask={`url(#ppre-${id})`} fill={color}>
            <path data-torso d={TORSO} />
            <path d={FEET} />
          </g>
          {!spec.hideArms && <>
            <ArmShape arm={spec.left} side="left" color={color} still={still} />
            <ArmShape arm={spec.right} side="right" color={color} still={still} propOverride={prop} />
          </>}
          {/* on top of the arm roots, which sit under the cheeks */}
          {cheeks && <g fill={LIME} opacity={0.9}><ellipse cx={146} cy={204} rx={13} ry={8} /><ellipse cx={256} cy={199} rx={12} ry={8} /></g>}
        </motion.g>
        <AnimatePresence>{cover && <Hands key="hands" color={color} peek={!!peek} still={still} />}</AnimatePresence>
        {(pose === "celebrate" || pose === "cheer") && !still && <Sparkles />}
        {pose === "think" && !still && <ThinkDots />}
      </motion.g>
    </motion.svg>
    <AnimatePresence>
      {say && <motion.div key={String(typeof say === "string" ? say : "say")}
        initial={{ opacity: 0, scale: 0.85, y: 8 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0, scale: 0.85 }}
        transition={{ type: "spring", stiffness: 300, damping: 26 }}
        className={cn("absolute z-10 w-max max-w-[min(15rem,55vw)] rounded-2xl px-3.5 py-2 text-sm font-semibold leading-snug text-ink shadow-lift",
          saySide === "right" && "bottom-[78%] left-[62%] origin-bottom-left",
          saySide === "left" && "bottom-[78%] right-[62%] origin-bottom-right",
          saySide === "top" && "bottom-[96%] left-1/2 -translate-x-1/2 origin-bottom",
          sayTone === "lime" ? "bg-lime text-navy" : "bg-white")}>
        {say}
        <span aria-hidden className={cn("absolute -bottom-[6px] size-3.5 rotate-45 rounded-[3px]",
          saySide === "right" && "left-4", saySide === "left" && "right-4", saySide === "top" && "left-1/2 -ml-2",
          sayTone === "lime" ? "bg-lime" : "bg-white")} />
      </motion.div>}
    </AnimatePresence>
  </div>;
}

/** Where the pupils sit inside the eyes (SVG units), turned towards `lookAt`. null = no pupils (the classic look). */
function usePupil(box: RefObject<HTMLDivElement | null>, lookAt: { x: number; y: number } | null | undefined, size: number) {
  const [p, setP] = useState<{ x: number; y: number } | null>(null);
  useLayoutEffect(() => {
    if (lookAt === undefined) { setP(null); return; }
    const r = box.current?.getBoundingClientRect();
    if (!lookAt || !r) { setP({ x: 0, y: 4 }); return; }
    // eyes are about 39% down the figure; the further the point, the closer to the edge of the eye
    const dx = lookAt.x - (r.left + r.width / 2), dy = lookAt.y - (r.top + r.height * 0.39);
    const d = Math.hypot(dx, dy) || 1, k = d / (d + size * 0.6);
    setP({ x: (dx / d) * k * 7, y: (dy / d) * k * 11 });
  }, [lookAt?.x, lookAt?.y, lookAt === null, lookAt === undefined, size]); // eslint-disable-line react-hooks/exhaustive-deps
  return p;
}

/** Both hands over the eyes (pose "cover"): arms from inside the body, mittens on the eyes, a soft outline so they
    read against a body of the same colour. `peek` slides them down so the top of the eyes shows. */
function Hands({ color, peek, still }: { color: string; peek: boolean; still: boolean }) {
  const ring = "rgb(8 7 43 / 0.22)";
  const t: Transition = still ? { duration: 0 } : { type: "spring", stiffness: 320, damping: 24 };
  return <motion.g initial={{ y: 90, opacity: 0 }} animate={{ y: peek ? 26 : 0, opacity: 1 }} exit={{ y: 90, opacity: 0 }} transition={t}>
    {[["M110 236 Q120 200 160 172", 168, 158, -12], ["M290 232 Q282 196 240 168", 234, 155, 12]].map(([d, cx, cy, rot], k) => <g key={k}>
      <path d={d as string} fill="none" stroke={ring} strokeWidth="40" strokeLinecap="round" />
      <path d={d as string} fill="none" stroke={color} strokeWidth="32" strokeLinecap="round" />
      <ellipse cx={cx as number} cy={cy as number} rx="31" ry="35" fill={color} stroke={ring} strokeWidth="4" transform={`rotate(${rot} ${cx} ${cy})`} />
    </g>)}
  </motion.g>;
}

function useBlink(still: boolean) {
  const [closed, setClosed] = useState(false);
  useEffect(() => {
    if (still) return;
    let t: number;
    const loop = () => {
      t = window.setTimeout(() => { setClosed(true); window.setTimeout(() => setClosed(false), 130); loop(); }, 2400 + Math.random() * 2600);
    };
    loop();
    return () => window.clearTimeout(t);
  }, [still]);
  return closed;
}

function Sparkles() {
  const stars = [[40, 40, 0], [360, 30, 0.2], [380, 220, 0.4], [20, 200, 0.6], [200, -30, 0.3]] as const;
  return <g>{stars.map(([x, y, d], i) => <motion.path key={i} d="M0 -16 4 -4 16 0 4 4 0 16 -4 4 -16 0 -4 -4Z"
    fill={i % 2 ? "var(--color-lime)" : "var(--color-brand-300)"}
    initial={{ x, y, scale: 0 }} animate={{ x, y, scale: [0, 1.3, 0], rotate: [0, 90] }}
    transition={{ duration: 1.2, delay: d, repeat: Infinity, repeatDelay: 0.4 }} />)}</g>;
}

function ThinkDots() {
  return <g>{[0, 1, 2].map((i) => <motion.circle key={i} cx={300 + i * 30} cy={40 - i * 14} r={8 + i * 3}
    fill="var(--color-brand-200)"
    animate={{ opacity: [0.2, 1, 0.2] }} transition={{ duration: 1.4, delay: i * 0.25, repeat: Infinity }} />)}</g>;
}
