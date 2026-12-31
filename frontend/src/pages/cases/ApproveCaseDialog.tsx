import { useTranslation } from "react-i18next";
import type { Outcome } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { Modal } from "../../components/Modal";
import type { CaseAlarm } from "./api";

type Different = Pick<CaseAlarm, "id" | "ref" | "title" | "found">;

/** Before the approval of a case that would close alarms nobody analysed (`unseen`) or that their own analysis found to be
 *  something else (`different`), or with alarms its verdict was not given (`later`: they stay open, and so does the case). */
export function ApproveCaseDialog({ later, unseen, different, outcome, approveLabel, pending, error, onApprove, onAnalyse, onClose }: {
  later: string[]; unseen: string[]; different: Different[]; outcome: Outcome | null; approveLabel: string;
  pending: boolean; error: unknown; onApprove: () => void; onAnalyse: () => void; onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const list = (refs: string[]) => new Intl.ListFormat(i18n.language, { type: "conjunction" }).format(refs);
  const said = (o: Outcome | null) => (o ? t(`outcome.${o}`) : t("investigation.undetermined"));
  return (
    <Modal title={t(unseen.length ? "cases.unseen_title" : different.length ? "cases.different_title" : "cases.joined_title")} onClose={onClose} footer={unseen.length || later.length ? <>
      <button className="btn" type="button" disabled={pending} onClick={onApprove}>{approveLabel}</button>
      <button className="btn primary" type="button" disabled={pending} onClick={onAnalyse}>{t("investigation.menu_case_verdict")}</button>
    </> : <>{/* Those with their own analysis have nothing to analyse again. */}
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="button" disabled={pending} onClick={onApprove}>{approveLabel}</button>
    </>}>
      {unseen.length > 0 && <p style={{ margin: 0 }}>{t("cases.unseen_text", { count: unseen.length, refs: list(unseen), outcome: said(outcome) })}</p>}
      {different.length > 0 && <>
        <p style={{ margin: 0 }}>{t("cases.different_text", { outcome: said(outcome) })}</p>
        <ul className="dialog-list">{different.map((a) => <li key={a.id}><span className="mono">{a.ref ?? a.title}</span> {said(a.found?.outcome ?? null)}</li>)}</ul>
        <p className="muted" style={{ margin: 0 }}>{t("cases.different_hint")}</p></>}
      {later.length > 0 && <>
        <p style={{ margin: 0 }}>{t("cases.joined_text", { count: later.length, refs: list(later) })}</p>
        <p className="muted" style={{ margin: 0 }}>{t("cases.joined_open")}</p></>}
      <ErrorAlert error={error} />
    </Modal>
  );
}
