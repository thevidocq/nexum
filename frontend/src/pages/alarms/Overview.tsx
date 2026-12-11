import { useRef, useState } from "react";
import type { Alarm } from "../../api/types";
import { DetectionSection, EntitiesSection, SeriesSection } from "./AlarmSections";
import { RawSection } from "./RawSection";

/** The alarm at a glance, one card read top to bottom, one section per question of the analyst: what happened
 *  (detection), who or what is involved (entities), the occurrences of its series, and the original event. What
 *  the AI and the analyst think is in the AI band and the timeline. Every section has the same heading and the same
 *  label | value rows. */
export function Overview({ alarm, occurrence }: { alarm: Alarm; occurrence?: string | null }) {
  const [raw, setRaw] = useState(false);
  const rawRef = useRef<HTMLDivElement>(null);
  const openRaw = () => {
    setRaw(true);
    requestAnimationFrame(() => rawRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  };
  return (
    <section className="panel overview-card">
      <DetectionSection alarm={alarm} onOpenRaw={openRaw} />
      <EntitiesSection alarm={alarm} />
      <SeriesSection alarm={alarm} highlight={occurrence} />
      <RawSection ref={rawRef} alarmId={alarm.id} open={raw} onToggle={() => setRaw((o) => !o)} />
    </section>
  );
}
