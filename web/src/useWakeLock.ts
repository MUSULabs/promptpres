import { useEffect } from "react";

/** Keep the screen on while `active` (a long take or upload), so a phone or laptop does not dim, lock and
 *  stop the camera or pause the upload. The browser drops the lock when the tab is hidden, so it is asked
 *  for again when the tab comes back. Browsers without the API, or that refuse, behave as before. */
export function useWakeLock(active: boolean) {
  useEffect(() => {
    if (!active || !("wakeLock" in navigator)) return;
    let lock: WakeLockSentinel | null = null;
    let gone = false;
    const take = () => {
      if (document.visibilityState !== "visible") return;
      navigator.wakeLock.request("screen").then((l) => {
        if (gone) void l.release().catch(() => {});
        else lock = l;
      }).catch(() => {});
    };
    take();
    document.addEventListener("visibilitychange", take);
    return () => {
      gone = true;
      document.removeEventListener("visibilitychange", take);
      void lock?.release().catch(() => {});
    };
  }, [active]);
}
