import { useIsMutating, useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import { useToast } from "../../components/Feedback";
import type { CaseDetail, MergeProposal } from "./api";
import { useCaseName } from "./name";
import { staleCase } from "./staleCase";

/** Proposals to merge another case with this one (an alarm matched both). Merging or dismissing is the analyst's;
 *  Nexum never merges cases on its own. */
export function MergeProposals({ kase, canWrite }: { kase: CaseDetail; canWrite: boolean }) {
  const { t } = useTranslation();
  return (
    <div className="pgroup">
      <h3 className="pgroup-h">{t("cases.merge_title")}</h3>
      {kase.merge_proposals.map((p) => <Proposal key={p.id} kase={kase} p={p} canWrite={canWrite} />)}
    </div>
  );
}

function Proposal({ kase, p, canWrite }: { kase: CaseDetail; p: MergeProposal; canWrite: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const caseName = useCaseName();
  const changing = ["case-change", kase.id];
  const busy = useIsMutating({ mutationKey: changing }) > 0;
  /** Pending until the case is read again, with its new version. */
  const done = () => {
    const read = qc.invalidateQueries({ queryKey: ["case", kase.id] });
    void qc.invalidateQueries({ queryKey: ["cases"] });
    void qc.invalidateQueries({ queryKey: ["case-counts"] });
    return read;
  };
  const merge = useMutation({
    mutationKey: changing,
    mutationFn: () => api.post(`/api/v1/cases/${kase.id}/merge`, { version: kase.version, other_id: p.case_id,
      other_version: p.version }),
    onSuccess: done, onError: (e) => { toast.error(e); staleCase(qc, e, kase.id); },
  });
  const dismiss = useMutation({
    mutationKey: changing,
    mutationFn: () => api.post(`/api/v1/cases/${kase.id}/merge-proposals/${p.id}/dismiss`),
    onSuccess: done, onError: (e) => { toast.error(e); staleCase(qc, e, kase.id); },
  });
  return (
    <div className="merge-row">
      <span><Link className="mono" to={`/cases/${p.case_id}`}>{p.ref}</Link> · {caseName(p.subjects)}
        {p.alarm_ref && <> — {t("cases.merge_because", { ref: p.alarm_ref })}</>}</span>
      {canWrite && (
        <span className="merge-actions">
          <button type="button" className="btn" disabled={busy} onClick={() => dismiss.mutate()}>{t("cases.merge_dismiss")}</button>
          <button type="button" className="btn" disabled={busy} onClick={() => merge.mutate()}>
            {t("cases.merge_into", { ref: kase.ref })}</button>
        </span>
      )}
    </div>
  );
}
