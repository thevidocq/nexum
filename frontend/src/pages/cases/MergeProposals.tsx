import { useIsMutating, useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import { useToast } from "../../components/Feedback";
import type { CaseDetail } from "./api";
import { shortName } from "./name";
import { staleCase } from "./staleCase";

/** The actions on another case: merging it into this one or dismissing the proposal. Nexum never merges on its own. */
function useOther(kase: CaseDetail) {
  const qc = useQueryClient();
  const toast = useToast();
  const changing = ["case-change", kase.id];
  const busy = useIsMutating({ mutationKey: changing }) > 0;
  /** Pending until the case is read again, with its new version. */
  const done = () => {
    const read = qc.invalidateQueries({ queryKey: ["case", kase.id] });
    void qc.invalidateQueries({ queryKey: ["cases"] });
    void qc.invalidateQueries({ queryKey: ["case-counts"] });
    return read;
  };
  const onError = (e: Error) => { toast.error(e); staleCase(qc, e, kase.id); };
  const merge = useMutation({ mutationKey: changing, onSuccess: done, onError,
    mutationFn: (o: { case_id: string; version: number }) => api.post(`/api/v1/cases/${kase.id}/merge`, { version: kase.version,
      other_id: o.case_id, other_version: o.version }) });
  const dismiss = useMutation({ mutationKey: changing, onSuccess: done, onError,
    mutationFn: (id: string) => api.post(`/api/v1/cases/${kase.id}/merge-proposals/${id}/dismiss`) });
  return { busy, merge, dismiss };
}

/** The cases where the verdict finds the same attack: said in the verdict, with the way to join them. */
export function SameAttack({ kase, canWrite }: { kase: CaseDetail; canWrite: boolean }) {
  const { t } = useTranslation();
  const { busy, merge } = useOther(kase);
  return <>{(kase.same_attack ?? []).map((x) => (
    <div key={x.case_id} className="same-attack" role="note">
      <div><b>{t("cases.same_attack_in")} <Link className="mono" to={`/cases/${x.case_id}`}>{x.ref}</Link></b>
        <div className="muted">{x.alarms.map((a) => `${a.ref ?? ""} ${a.title}`.trim()).join(" · ")}</div></div>
      {canWrite && <button type="button" className="btn" disabled={busy} onClick={() => merge.mutate(x)}>{t("cases.merge_ref", { ref: x.ref })}</button>}
    </div>
  ))}</>;
}

/** The other cases with something in common (an alarm matched both), one line each. */
export function MergeProposals({ kase, canWrite }: { kase: CaseDetail; canWrite: boolean }) {
  const { t } = useTranslation();
  const { busy, merge, dismiss } = useOther(kase);
  const list = kase.merge_proposals.filter((p) => !kase.same_attack?.some((x) => x.case_id === p.case_id));
  if (!list.length) return null;
  return (
    <div className="pgroup">
      <h3 className="pgroup-h">{t("cases.merge_title")}<span>{list.length}</span></h3>
      {list.map((p) => (
        <div key={p.id} className="merge-row">
          <span><Link className="mono" to={`/cases/${p.case_id}`}>{p.ref}</Link> <span>{p.name ?? shortName(p.subjects)}</span>
            {p.alarm_ref && <span className="muted"> · {t("cases.merge_shared", { ref: p.alarm_ref })}</span>}</span>
          {canWrite && (
            <span className="merge-actions">
              <button type="button" className="link-btn" disabled={busy} onClick={() => merge.mutate(p)}>{t("cases.merge")}</button>
              <button type="button" className="link-btn" disabled={busy} onClick={() => dismiss.mutate(p.id)}>{t("cases.merge_dismiss")}</button>
            </span>
          )}
        </div>
      ))}
    </div>
  );
}
