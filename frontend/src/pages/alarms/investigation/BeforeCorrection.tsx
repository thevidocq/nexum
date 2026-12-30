import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { CaseAlarmLine } from "../../../api/types";
import { Markdown } from "../../../components/Markdown";

interface Corrected {
  alarms?: CaseAlarmLine[];
  /** What was first written in place of the corrected texts; of a case, by the alarm's id. */
  before: { hypothesis?: string; rationale?: string; alarms?: Record<string, string | null> };
}

/** The classification is written before the queries: where the verdict corrected it, says so and gives the first text. */
export function BeforeCorrection({ alarms = [], before }: Corrected) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const lines = [
    { name: t("investigation.kv_hypothesis"), text: before.hypothesis },
    { name: t("investigation.kv_rationale"), text: before.rationale },
    ...alarms.map((a) => ({ name: a.ref || a.title, text: before.alarms?.[a.alarm_id] })),
  ].filter((x) => x.text);
  return (
    <div className="kv-row"><span className="k">{t("investigation.kv_corrected")}</span>
      <span className="v">{t("investigation.cls_corrected")}
        {lines.length > 0 && <button type="button" className="link-btn mentis-toggle" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          {t(open ? "investigation.cls_before_hide" : "investigation.cls_before_show")}</button>}
        {open && <div className="mentis-answer md">{lines.map((x) => <div key={x.name}><b>{x.name}</b><Markdown text={x.text!} /></div>)}</div>}
      </span></div>
  );
}
