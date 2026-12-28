import { useIsMutating, useMutation, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import { useToast } from "../../components/Feedback";
import { Tree, TreeNode } from "../../components/Tree";
import { usePhone } from "../../components/usePhone";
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

/** The other cases tied to this one: those where the verdict finds the same attack, then those that an alarm matched too
 *  (proposed when it came in, before any investigation). Opened, each says why it is here. `node`: the last branch of the
 *  case's composition; else a section of its own, while there is no verdict to decide. */
export function LinkedCases({ kase, canWrite, panel = false, node = false }: { kase: CaseDetail; canWrite: boolean; panel?: boolean; node?: boolean }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const { busy, merge, dismiss } = useOther(kase);
  const same = kase.same_attack ?? [];
  const common = kase.merge_proposals.filter((p) => !same.some((x) => x.case_id === p.case_id));
  if (!same.length && !common.length) return null;
  const attack = kase.investigation?.outcome === "true_positive_malicious";
  const actions = (o: { case_id: string; version: number }, proposal?: string) => canWrite && (
    <span className="linked-act">
      <button type="button" className="link-btn" disabled={busy} onClick={() => merge.mutate(o)}>{t("cases.merge")}</button>
      {proposal && <button type="button" className="link-btn" disabled={busy} onClick={() => dismiss.mutate(proposal)}>{t("cases.merge_dismiss")}</button>}
    </span>
  );
  const row = (o: { case_id: string; ref: string; name: string | null; subjects: string[] }, tie: ReactNode) => <>
    <Link className="mono tree-id" to={`/cases/${o.case_id}`}>{o.ref}</Link>
    <span className="tree-name" title={o.name ?? o.subjects.join(", ")}>{o.name ?? shortName(o.subjects)}</span>
    <span className="tree-count">{tie}</span></>;
  const rows = <>
        {same.map((x) => (
          <TreeNode key={x.case_id} name={x.ref} row={<>{row(x, <b>{t(attack ? "cases.part_same" : "cases.part_same_activity")}</b>)}{!phone && actions(x)}</>}>
            {x.alarms.map((a) => (
              <TreeNode key={a.id} name={a.ref ?? a.title} row={<>
                <Link className="mono tree-id" to={`/alarms/${a.id}`}>{a.ref ?? "—"}</Link>
                <Link className="tree-name" to={`/alarms/${a.id}`}>{a.title}</Link></>} />
            ))}
            {phone && canWrite && <li className="tree-note">{actions(x)}</li>}
          </TreeNode>
        ))}
        {common.map((p) => (
          <TreeNode key={p.id} name={p.ref} row={<>{row(p, t("cases.linked_common"))}{!phone && actions(p, p.id)}</>}>
            {(p.alarm_ref || phone) && <li className="tree-note">
              {p.alarm_ref && <p>{t("cases.merge_shared", { ref: p.alarm_ref })}</p>}
              {phone && actions(p, p.id)}</li>}
          </TreeNode>
        ))}
  </>;
  if (node) return <TreeNode name={t("cases.linked_title")} className="top" row={<><span className="tree-name strong">{t("cases.linked_title")} <i>{same.length + common.length}</i></span>
    <span className="tree-count">{same.length ? t("cases.linked_same", { count: same.length }) : t("cases.linked_common")}</span></>}>{rows}</TreeNode>;
  return (
    <div className={panel ? "panel linked" : "linked"}>
      <h3 className="pgroup-h">{t("cases.linked_title")}<span>{same.length + common.length}</span></h3>
      <Tree>{rows}</Tree>
    </div>
  );
}
