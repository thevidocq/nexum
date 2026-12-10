import { useRef, useState } from "react";
import type { Alarm, Investigation } from "../../api/types";
import { DetectionSection, EntitiesSection } from "./AlarmSections";
import { AssessmentSection } from "./AssessmentSection";
import { OverviewClassification } from "./OverviewClassification";
import { RawSection } from "./RawSection";

/** The alarm at a glance, one card read top to bottom, one section per question of the analyst: what happened
 *  (detection), who or what is involved (entities), how the AI reads it (classification), what we think
 *  (assessment: the analyst's analysis and the AI verdict), and the original event. Every section has the same
 *  heading and the same label | value rows. */
export function Overview({ alarm, canWrite, runs, onNewAnalysis, onOpenAnalyses, onOpenVerdict }: {
  alarm: Alarm; canWrite: boolean; runs?: Investigation[];
  onNewAnalysis: () => void; onOpenAnalyses: () => void; onOpenVerdict: () => void;
}) {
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
      {runs && <OverviewClassification runs={runs} />}
      <AssessmentSection alarmId={alarm.id} canWrite={canWrite} runs={runs} onNew={onNewAnalysis}
        onOpenAnalyses={onOpenAnalyses} onOpenVerdict={onOpenVerdict} />
      <RawSection ref={rawRef} alarmId={alarm.id} open={raw} onToggle={() => setRaw((o) => !o)} />
    </section>
  );
}
