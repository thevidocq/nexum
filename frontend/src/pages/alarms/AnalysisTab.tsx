import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AiRunResult, AnalysisVersion, Outcome } from "../../api/types";
import { OUTCOMES } from "../../components/AlarmBits";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";
import { useAnalysis } from "./useAlarmData";

type Fields = Pick<AnalysisVersion, "hypothesis" | "evidence" | "impact" | "recommendations" | "proposed_outcome">;
const TEXT_FIELDS = ["hypothesis", "evidence", "impact", "recommendations"] as const;
const EMPTY: Fields = { hypothesis: "", evidence: "", impact: "", recommendations: "", proposed_outcome: null };

const fromVersion = (v?: AnalysisVersion): Fields => v
  ? { hypothesis: v.hypothesis ?? "", evidence: v.evidence ?? "", impact: v.impact ?? "", recommendations: v.recommendations ?? "",
      proposed_outcome: v.proposed_outcome }
  : EMPTY;
const fromAi = (r: AiRunResult): Fields => ({
  hypothesis: r.hypothesis ?? "", impact: r.impact ?? "", recommendations: r.recommendations ?? "",
  evidence: (r.evidence ?? []).map((e) => `- ${e.finding}`).join("\n"), proposed_outcome: r.proposed_outcome ?? null,
});

/** The analyst's analysis, read as a document and edited on request. `draft`: an AI analysis to start from
 *  (from the assistant's *Use in the analysis*); nothing is saved until the analyst saves. */
export function AnalysisTab({ alarmId, canWrite, draft }: { alarmId: string; canWrite: boolean; draft?: AiRunResult | null }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useAnalysis(alarmId);
  const latest = q.data?.[0];
  const [shown, setShown] = useState<number | null>(null);
  const viewing = q.data?.find((v) => v.version === shown) ?? latest;
  const isLatest = !viewing || viewing === latest;
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<Fields>(EMPTY);
  useEffect(() => { if (!editing) setForm(fromVersion(viewing)); }, [viewing?.version, editing]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = useMutation({
    mutationFn: () => api.post<AnalysisVersion>(`/api/v1/alarms/${alarmId}/analysis`, { base_version: latest?.version ?? 0, ...form }),
    onSuccess: () => {
      setShown(null);
      setEditing(false);
      void qc.invalidateQueries({ queryKey: ["analysis", alarmId] });
      toast.success(t("analysis.saved"));
    },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  const startEdit = (initial?: Fields) => { setShown(null); setForm(initial ?? fromVersion(latest)); setEditing(true); };
  useEffect(() => { if (draft && canWrite) startEdit(fromAi(draft)); }, [draft]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="doc">
      <div className="doc-bar">
        <h2 className="doc-title">{t("alarm.analysis_section")}</h2>
        {q.data && q.data.length > 0 ? (
          <select className="input doc-version" aria-label={t("analysis.version")} value={viewing?.version} disabled={editing}
            onChange={(e) => setShown(Number(e.target.value))}>
            {q.data.map((v) => (
              <option key={v.version} value={v.version}>
                {t("analysis.version_label", { n: v.version, author: v.author_label, date: formatDateTime(v.created_at) })}
              </option>
            ))}
          </select>
        ) : <span className="muted">{q.data ? t("analysis.none") : ""}</span>}
        {!isLatest && <span className="tag warn">{t("analysis.old_version")}</span>}
        {canWrite && isLatest && !editing && (
          <button className="btn small doc-action" type="button" onClick={() => startEdit()}>
            {latest ? t("common.edit") : t("alarm.write_analysis")}
          </button>
        )}
      </div>
      <ErrorAlert error={save.error ?? q.error} />

      {editing ? (
        <form className="doc-form" onSubmit={submit}>
          {TEXT_FIELDS.map((f) => (
            <label key={f} className="field">
              <span>{t(`analysis.${f}`)}</span>
              <textarea className="input" rows={f === "evidence" ? 6 : 4} maxLength={20000} value={form[f] ?? ""}
                onChange={(e) => setForm({ ...form, [f]: e.target.value })} />
            </label>
          ))}
          <label className="field doc-outcome">
            <span>{t("analysis.proposed_outcome")}</span>
            <select className="input" value={form.proposed_outcome ?? ""}
              onChange={(e) => setForm({ ...form, proposed_outcome: (e.target.value || null) as Outcome | null })}>
              <option value="">—</option>
              {OUTCOMES.map((o) => <option key={o} value={o}>{t(`outcome.${o}`)}</option>)}
            </select>
          </label>
          <div className="doc-form-foot">
            <span className="muted">{t("analysis.save_hint")}</span>
            <button className="btn" type="button" onClick={() => setEditing(false)}>{t("common.cancel")}</button>
            <button className="btn primary" type="submit" disabled={save.isPending}>{t("analysis.save")}</button>
          </div>
        </form>
      ) : viewing ? (
        <AnalysisText fields={fromVersion(viewing)} />
      ) : null}

    </div>
  );
}

/** One analysis read as a document: a heading per part, the text below it. */
function AnalysisText({ fields }: { fields: Fields }) {
  const { t } = useTranslation();
  return (
    <>
      {TEXT_FIELDS.map((f) => (
        <section key={f} className="doc-section">
          <h3>{t(`analysis.${f}`)}</h3>
          {fields[f] ? <p>{fields[f]}</p> : <p className="muted">—</p>}
        </section>
      ))}
      <section className="doc-section">
        <h3>{t("analysis.proposed_outcome")}</h3>
        <p className="doc-outcome-value">{fields.proposed_outcome ? t(`outcome.${fields.proposed_outcome}`) : "—"}</p>
      </section>
    </>
  );
}
