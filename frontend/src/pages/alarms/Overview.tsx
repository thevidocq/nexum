import type { Alarm } from "../../api/types";
import { DetectionSection, EntitiesSection } from "./AlarmSections";
import { AssessmentSection } from "./AssessmentSection";

/** The alarm at a glance, one card read top to bottom, one section per question of the analyst: what happened
 *  (detection), who or what is involved (entities), what we think (assessment). Every section has the same heading
 *  and the same label | value rows. Related alarms close the page, under the card. */
export function Overview({ alarm, canWrite, withAi, onOpenRaw, onNewAnalysis, onOpenAnalyses }: {
  alarm: Alarm; canWrite: boolean; withAi: boolean;
  onOpenRaw: () => void; onNewAnalysis: () => void; onOpenAnalyses: () => void;
}) {
  return (
    <section className="panel overview-card">
      <DetectionSection alarm={alarm} onOpenRaw={onOpenRaw} />
      <EntitiesSection alarm={alarm} />
      <AssessmentSection alarmId={alarm.id} canWrite={canWrite} withAi={withAi} onNew={onNewAnalysis} onOpenAnalyses={onOpenAnalyses} />
    </section>
  );
}
