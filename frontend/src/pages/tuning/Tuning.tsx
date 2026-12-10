import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";
import { PageHead } from "../../layouts/Shell";

type Status = "open" | "accepted" | "dismissed" | "all";
const VIEWS: Status[] = ["open", "accepted", "dismissed", "all"];

interface Proposal {
  id: string;
  organization: string | null;
  connector: string | null;
  rule_name: string;
  status: Exclude<Status, "all">;
  false_positives: number;
  window_days: number;
  common: { type: string; value: string; share: number }[];
  query_language: string | null;
  exclusion: string;
  rationale: string;
  drafted_by: "rules" | "model";
  decided_label: string | null;
  decided_at: string | null;
  note: string | null;
  version: number;
  created_at: string;
}

/** Detection tuning: rules whose alarms analysts keep closing as false positive, with what those alarms have in
 *  common and the exclusion Nexum proposes. Accepting records the decision; the rule is changed in the SIEM. */
export function Tuning() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const view = (VIEWS.includes(params.get("view") as Status) ? params.get("view") : "open") as Status;
  const list = useQuery({ queryKey: ["tuning", view], queryFn: () => api.get<Proposal[]>(`/api/v1/tuning?status=${view}`) });
  return (
    <>
      <PageHead crumb={t("nav.operations")} title={t("tuning.title")} />
      <div className="view-chips" role="tablist">
        {VIEWS.map((v) => (
          <button key={v} type="button" role="tab" aria-selected={view === v} onClick={() => setParams(v === "open" ? {} : { view: v })}>
            {t(`tuning.view_${v}`)}
          </button>
        ))}
      </div>
      <ErrorAlert error={list.error} />
      {(list.data ?? []).map((p) => <ProposalCard key={p.id} p={p} />)}
      {!list.isLoading && (list.data ?? []).length === 0 && <section className="panel"><div className="empty">{t(`tuning.empty_${view}`)}</div></section>}
    </>
  );
}

function ProposalCard({ p }: { p: Proposal }) {
  const { t } = useTranslation();
  const { can } = useAuth();
  const qc = useQueryClient();
  const [exclusion, setExclusion] = useState(p.exclusion);
  const [note, setNote] = useState("");
  const decide = useMutation({
    mutationFn: (decision: "accepted" | "dismissed") => api.post(`/api/v1/tuning/${p.id}/decision`,
      { decision, version: p.version, note: note || null, exclusion: decision === "accepted" ? exclusion : null }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["tuning"] }),
  });
  const open = p.status === "open" && can("alarm.handle");
  return (
    <section className="panel tuning-card">
      <div className="panel-head">{p.rule_name}
        <span className="ph-right muted">{p.organization} · {p.connector}</span></div>
      <div className="kv-rows tuning-body">
        <div className="kv-row"><span className="k">{t("tuning.false_positives")}</span>
          <span className="v">{t("tuning.fp_line", { count: p.false_positives, days: p.window_days })}</span></div>
        <div className="kv-row"><span className="k">{t("tuning.common")}</span>
          <span className="v">{p.common.length ? p.common.map((c) => (
            <div key={`${c.type}:${c.value}`}><span className="muted">{c.type}</span> <span className="mono">{c.value}</span>
              <span className="muted"> · {Math.round(c.share * 100)}%</span></div>)) : <span className="muted">{t("tuning.no_common")}</span>}</span></div>
        <div className="kv-row"><span className="k">{t("tuning.rationale")}</span>
          <span className="v">{p.drafted_by === "rules"
            ? t(p.common.length ? "tuning.rules_rationale" : "tuning.rules_rationale_none", { count: p.false_positives, days: p.window_days })
            : p.rationale}<div className="hint">{t(`tuning.drafted_${p.drafted_by}`)}</div></span></div>
        <div className="kv-row"><span className="k">{t("tuning.exclusion", { lang: (p.query_language ?? "kql").toUpperCase() })}</span>
          <span className="v">{open
            ? <textarea className="input mono" rows={Math.min(8, exclusion.split("\n").length + 1)} value={exclusion} onChange={(e) => setExclusion(e.target.value)} />
            : <pre className="query">{p.exclusion}</pre>}</span></div>
        {p.status !== "open" && (
          <div className="kv-row"><span className="k">{t("tuning.decision")}</span>
            <span className="v">{t(`tuning.status_${p.status}`)} · {p.decided_label} · {p.decided_at && formatDateTime(p.decided_at)}
              {p.note && <div className="hint">{p.note}</div>}</span></div>
        )}
      </div>
      {open && (
        <div className="decision-bar tuning-actions">
          <input className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} placeholder={t("tuning.note_placeholder")} />
          <button className="btn" type="button" disabled={decide.isPending} onClick={() => decide.mutate("dismissed")}>{t("tuning.dismiss")}</button>
          <button className="btn primary" type="button" disabled={decide.isPending} onClick={() => decide.mutate("accepted")}>{t("tuning.accept")}</button>
        </div>
      )}
      <ErrorAlert error={decide.error} />
    </section>
  );
}
