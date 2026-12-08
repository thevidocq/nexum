import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AiRunResult, Analysis, Outcome } from "../../api/types";
import { OUTCOMES } from "../../components/AlarmBits";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";
import { useAnalyses } from "./useAlarmData";

type Fields = Pick<Analysis, "hypothesis" | "evidence" | "impact" | "recommendations" | "proposed_outcome" | "note">;
const TEXT_FIELDS = ["hypothesis", "evidence", "impact", "recommendations"] as const;
const EMPTY: Fields = { hypothesis: "", evidence: "", impact: "", recommendations: "", proposed_outcome: null, note: "" };

const fromAi = (r: AiRunResult): Fields => ({
  ...EMPTY,
  hypothesis: r.hypothesis ?? "", impact: r.impact ?? "", recommendations: r.recommendations ?? "",
  evidence: (r.evidence ?? []).map((e) => `- ${e.finding}`).join("\n"), proposed_outcome: r.proposed_outcome ?? null,
});

/** The analyses of the alarm, newest first. An analysis is never changed: the analyst adds a new one, which can
 *  say in its note that it replaces an earlier one. `draft`: an AI analysis to start from (from the assistant's
 *  *Use in the analysis*); nothing is saved until the analyst saves. `compose`: open the form (from the overview). */
export function AnalysisTab({ alarmId, canWrite, draft, compose, onComposed }: {
  alarmId: string; canWrite: boolean; draft?: AiRunResult | null; compose?: boolean; onComposed?: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useAnalyses(alarmId);
  const [writing, setWriting] = useState(false);
  const [form, setForm] = useState<Fields>(EMPTY);

  const save = useMutation({
    mutationFn: () => api.post<Analysis>(`/api/v1/alarms/${alarmId}/analysis`, form),
    onSuccess: () => {
      setWriting(false);
      void qc.invalidateQueries({ queryKey: ["analysis", alarmId] });
      void qc.invalidateQueries({ queryKey: ["alarm-audit", alarmId] });
      toast.success(t("analysis.saved"));
    },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  const start = (initial: Fields = EMPTY) => { save.reset(); setForm(initial); setWriting(true); };
  useEffect(() => { if (draft && canWrite) start(fromAi(draft)); }, [draft]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (compose && canWrite) { start(); onComposed?.(); } }, [compose]); // eslint-disable-line react-hooks/exhaustive-deps

  const list = q.data ?? [];
  return (
    <div className="doc">
      <div className="doc-bar">
        <h2 className="doc-title">{t("alarm.analysis_section")}</h2>
        {q.data && <span className="muted">{t("analysis.count", { count: list.length })}</span>}
        {canWrite && !writing && (
          <button className="btn small doc-action" type="button" onClick={() => start()}>{t("analysis.new")}</button>
        )}
      </div>
      <ErrorAlert error={save.error ?? q.error} />

      {writing && (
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
          {list.length > 0 && (
            <label className="field">
              <span>{t("analysis.note")}</span>
              <input className="input" maxLength={2000} value={form.note ?? ""} placeholder={t("analysis.note_hint")}
                onChange={(e) => setForm({ ...form, note: e.target.value })} />
            </label>
          )}
          <div className="doc-form-foot">
            <span className="muted">{t("analysis.save_hint")}</span>
            <button className="btn" type="button" onClick={() => setWriting(false)}>{t("common.cancel")}</button>
            <button className="btn primary" type="submit" disabled={save.isPending}>{t("analysis.save")}</button>
          </div>
        </form>
      )}

      {q.data && !list.length && !writing && <p className="muted">{t("analysis.none")}</p>}
      {list.map((a, i) => <AnalysisText key={a.id} analysis={a} current={i === 0} />)}
    </div>
  );
}

/** One analysis read as a document: who and when, the note, a heading per part. */
function AnalysisText({ analysis: a, current }: { analysis: Analysis; current: boolean }) {
  const { t } = useTranslation();
  return (
    <article className={`analysis-item${current ? "" : " earlier"}`}>
      <header className="analysis-meta">
        <strong>{a.proposed_outcome ? t(`outcome.${a.proposed_outcome}`) : t("alarm.no_outcome")}</strong>
        <span className="muted">{a.author_label} · {formatDateTime(a.created_at)}</span>
        {current && <span className="tag info">{t("analysis.current")}</span>}
      </header>
      {a.note && <p className="analysis-note">{a.note}</p>}
      {TEXT_FIELDS.filter((f) => a[f]).map((f) => (
        <section key={f} className="doc-section">
          <h3>{t(`analysis.${f}`)}</h3>
          <p>{a[f]}</p>
        </section>
      ))}
    </article>
  );
}
