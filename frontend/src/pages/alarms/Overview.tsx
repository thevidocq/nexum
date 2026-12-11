import type { Alarm } from "../../api/types";
import { DetectionSection, EntitiesSection, SeriesSection } from "./AlarmSections";

/** The alarm at a glance, one card read top to bottom, one section per question of the analyst: what happened
 *  (detection; *Original event* opens the event as the source sent it on the side), who or what is involved
 *  (entities), and the occurrences of its series. What the AI and the analyst think is in the AI band and the
 *  timeline. Every section has the same heading and the same label | value rows. */
export function Overview({ alarm, occurrence, onOpenRaw }: { alarm: Alarm; occurrence?: string | null; onOpenRaw: () => void }) {
  return (
    <section className="panel overview-card">
      <DetectionSection alarm={alarm} onOpenRaw={onOpenRaw} />
      <EntitiesSection alarm={alarm} />
      <SeriesSection alarm={alarm} highlight={occurrence} />
    </section>
  );
}
