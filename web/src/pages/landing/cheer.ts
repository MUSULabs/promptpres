/* Paper confetti from a button (the landing's "เริ่มใช้งานฟรี"). The library loads only on the first click, and
   nothing fires when the device asks for less motion. The click itself carries on (the link still jumps). */
const COLORS = ["#2823EF", "#D4F53C", "#FFFFFF"];

export function cheer(from: Element) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const r = from.getBoundingClientRect();
  const origin = { x: (r.left + r.width / 2) / window.innerWidth, y: (r.top + r.height / 2) / window.innerHeight };
  void import("canvas-confetti").then(({ default: confetti }) => {
    confetti({ particleCount: 90, spread: 75, startVelocity: 42, origin, colors: COLORS, shapes: ["square", "circle"], scalar: 0.9, zIndex: 90, disableForReducedMotion: true });
  }).catch(() => { /* offline: no confetti */ });
}
