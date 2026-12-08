import type { Alarm } from "../../api/types";
import { AlarmPanel } from "./AlarmPanel";
import { AssessmentPanel } from "./AssessmentPanel";

/** The alarm at a glance, read top to bottom: what the source reported (description, detection facts, entities),
 *  then where the assessment stands. Properties and the journal sit beside it; related alarms close the page. */
export function Overview({ alarm, canWrite, withAi, onOpenRaw, onNewAnalysis, onOpenAnalyses }: {
  alarm: Alarm; canWrite: boolean; withAi: boolean;
  onOpenRaw: () => void; onNewAnalysis: () => void; onOpenAnalyses: () => void;
}) {
  return (
    <>
      <AlarmPanel alarm={alarm} onOpenRaw={onOpenRaw} />
      <AssessmentPanel alarmId={alarm.id} canWrite={canWrite} withAi={withAi} onNew={onNewAnalysis} onOpenAnalyses={onOpenAnalyses} />
    </>
  );
}
