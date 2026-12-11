import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AiRunResult, Analysis, Outcome } from "../../api/types";
import { OUTCOMES } from "../../components/AlarmBits";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";

type Fields = Pick<Analysis, "hypothesis" | "evidence" | "impact" | "recommendations" | "proposed_outcome" | "note">;
const TEXT_FIELDS = ["hypothesis", "evidence", "impact", "recommendations"] as const;
const EMPTY: Fields = { hypothesis: "", evidence: "", impact: "", recommendations: "", proposed_outcome: null, note: "" };

const fromAi = (r: AiRunResult): Fields => ({
  ...EMPTY,
  hypothesis: r.hypothesis ?? "", impact: r.impact ?? "", recommendations: r.recommendations ?? "",
  evidence: (r.evidence ?? []).map((e) => `- ${e.finding}`).join("\n"), proposed_outcome: r.proposed_outcome ?? null,
});

/** A new analysis. An analysis is never changed: the analyst adds a new one, which can say in its note that it
 *  replaces an earlier one. `initial`: an AI analysis to start from (the assistant's *Use in the analysis*); nothing
 *  is saved until the analyst saves. */
export function AnalysisForm({ alarmId, initial, earlier, onDone }: {
  alarmId: string; initial?: AiRunResult | null; earlier: boolean; onDone: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState<Fields>(() => (initial ? fromAi(initial) : EMPTY));
  const save = useMutation({
    mutationFn: () => api.post<Analysis>(`/api/v1/alarms/${alarmId}/analysis`, form),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["analysis", alarmId] });
      toast.success(t("analysis.saved"));
      onDone();
    },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <form className="doc-form" onSubmit={submit}>
      <ErrorAlert error={save.error} />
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
      {earlier && (
        <label className="field">
          <span>{t("analysis.note")}</span>
          <input className="input" maxLength={2000} value={form.note ?? ""} placeholder={t("analysis.note_hint")}
            onChange={(e) => setForm({ ...form, note: e.target.value })} />
        </label>
      )}
      <div className="doc-form-foot">
        <span className="muted">{t("analysis.save_hint")}</span>
        <button className="btn" type="button" onClick={onDone}>{t("common.cancel")}</button>
        <button className="btn primary" type="submit" disabled={save.isPending}>{t("analysis.save")}</button>
      </div>
    </form>
  );
}

/** The earlier analyses, newest first, read as documents. */
export function AnalysisHistory({ analyses }: { analyses: Analysis[] }) {
  return <div className="analysis-history">{analyses.map((a) => <AnalysisText key={a.id} analysis={a} current={false} />)}</div>;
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
