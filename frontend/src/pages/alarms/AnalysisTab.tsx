import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AnalysisVersion, Outcome } from "../../api/types";
import { OUTCOMES } from "../../components/AlarmBits";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";
import { useAuth } from "../../auth/AuthContext";
import { AiPanel } from "./AiPanel";

type Fields = Pick<AnalysisVersion, "hypothesis" | "evidence" | "impact" | "recommendations" | "proposed_outcome">;
const TEXT_FIELDS = ["hypothesis", "evidence", "impact", "recommendations"] as const;
const EMPTY: Fields = { hypothesis: "", evidence: "", impact: "", recommendations: "", proposed_outcome: null };

export function AnalysisTab({ alarmId, canWrite }: { alarmId: string; canWrite: boolean }) {
  const { t } = useTranslation();
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["analysis", alarmId], queryFn: () => api.get<AnalysisVersion[]>(`/api/v1/alarms/${alarmId}/analysis`) });
  const latest = q.data?.[0];
  const [shown, setShown] = useState<number | null>(null);
  const [form, setForm] = useState<Fields>(EMPTY);
  const viewing = q.data?.find((v) => v.version === shown) ?? latest;
  const isLatest = !viewing || viewing === latest;

  useEffect(() => {
    if (viewing) setForm({ hypothesis: viewing.hypothesis ?? "", evidence: viewing.evidence ?? "", impact: viewing.impact ?? "",
      recommendations: viewing.recommendations ?? "", proposed_outcome: viewing.proposed_outcome });
  }, [viewing?.version]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = useMutation({
    mutationFn: () => api.post<AnalysisVersion>(`/api/v1/alarms/${alarmId}/analysis`, { base_version: latest?.version ?? 0, ...form }),
    onSuccess: () => {
      setShown(null);
      void qc.invalidateQueries({ queryKey: ["analysis", alarmId] });
      toast.success(t("analysis.saved"));
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const readOnly = !canWrite || !isLatest;

  return (
    <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
    {can("ai.use") && (
      <AiPanel alarmId={alarmId} canRun={canWrite} onUse={(r) => {
        setShown(null);
        setForm({ hypothesis: r.hypothesis ?? "", impact: r.impact ?? "", recommendations: r.recommendations ?? "",
          evidence: (r.evidence ?? []).map((e) => `- ${e.finding}`).join("\n"), proposed_outcome: r.proposed_outcome ?? null });
        toast.success(t("ai.copied"));
      }} />
    )}
    <form onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
        {q.data && q.data.length > 0 ? (
          <label className="muted" style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12 }}>
            {t("analysis.version")}
            <select className="input" style={{ width: "auto" }} value={viewing?.version} onChange={(e) => setShown(Number(e.target.value))}>
              {q.data.map((v) => (
                <option key={v.version} value={v.version}>
                  {t("analysis.version_label", { n: v.version, author: v.author_label, date: formatDateTime(v.created_at) })}
                </option>
              ))}
            </select>
          </label>
        ) : <span className="muted" style={{ fontSize: 12 }}>{t("analysis.none")}</span>}
        {!isLatest && <span className="tag warn">{t("analysis.old_version")}</span>}
      </div>
      <ErrorAlert error={save.error ?? q.error} />
      <div className="grid-2">
        {TEXT_FIELDS.map((f) => (
          <label key={f} className="field">
            <span>{t(`analysis.${f}`)}</span>
            <textarea className="input" rows={5} maxLength={20000} readOnly={readOnly} value={form[f] ?? ""}
              onChange={(e) => setForm({ ...form, [f]: e.target.value })} />
          </label>
        ))}
      </div>
      <label className="field" style={{ maxWidth: 360 }}>
        <span>{t("analysis.proposed_outcome")}</span>
        <select className="input" disabled={readOnly} value={form.proposed_outcome ?? ""}
          onChange={(e) => setForm({ ...form, proposed_outcome: (e.target.value || null) as Outcome | null })}>
          <option value="">—</option>
          {OUTCOMES.map((o) => <option key={o} value={o}>{t(`outcome.${o}`)}</option>)}
        </select>
      </label>
      {canWrite && isLatest && (
        <div><button className="btn primary" type="submit" disabled={save.isPending}>{t("analysis.save")}</button>
          <span className="muted" style={{ marginLeft: 10, fontSize: 12 }}>{t("analysis.save_hint")}</span></div>
      )}
    </form>
    </div>
  );
}
