import { useEffect, useState } from "react";

const REPLAY_MS = 45_000; // a whole investigation is played in at most this long

/** The moment the page shows, in milliseconds from the start: the present while the investigation runs, then the end,
 *  or where the analyst moved it or plays it again. `present`: the time now on the server's clock. */
export function useClock(running: boolean, present: () => number, end: number) {
  const [, tick] = useState(0);
  const [at, setAt] = useState<number | null>(null); // none: the end
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!running) return;
    setAt(null);
    setPlaying(false);
    const id = window.setInterval(() => tick((n) => n + 1), 250);
    return () => window.clearInterval(id);
  }, [running]);
  useEffect(() => {
    if (!playing) return;
    const speed = Math.max(1, end / REPLAY_MS);
    let last = performance.now();
    const id = window.setInterval(() => {
      const now = performance.now();
      const step = (now - last) * speed;
      last = now;
      setAt((t) => Math.min(end, (t ?? 0) + step));
    }, 80);
    return () => window.clearInterval(id);
  }, [playing, end]);
  useEffect(() => { if (playing && at !== null && at >= end) setPlaying(false); }, [playing, at, end]);
  return {
    at: running ? present() : at ?? end,
    playing,
    play: () => { if ((at ?? end) >= end) setAt(0); setPlaying(true); },
    pause: () => setPlaying(false),
    seek: (t: number) => { setPlaying(false); setAt(t); },
  };
}
