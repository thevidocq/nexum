import { useEffect, useState } from "react";

/** The moment the page shows, in milliseconds from the start: the present while the investigation runs (`present`: the
 *  time on the server's clock), its end once it is over. */
export function useMoment(running: boolean, present: () => number, end: number): number {
  const [, tick] = useState(0);
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => tick((n) => n + 1), 250);
    return () => window.clearInterval(id);
  }, [running]);
  return running ? present() : end;
}
