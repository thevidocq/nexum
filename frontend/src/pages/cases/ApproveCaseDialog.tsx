import { useTranslation } from "react-i18next";
import type { Outcome } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { Modal } from "../../components/Modal";

/** Before the approval of a case with alarms its verdict was not given (`later`: they stay open, and so does the case), or
 *  that the agent linked and nobody has analysed (`unseen`: they are closed): a new analysis assesses them, or the approval. */
export function ApproveCaseDialog({ later, unseen, outcome, approveLabel, pending, error, onApprove, onAnalyse, onClose }: {
  later: string[]; unseen: string[]; outcome: Outcome | null; approveLabel: string;
  pending: boolean; error: unknown; onApprove: () => void; onAnalyse: () => void; onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const list = (refs: string[]) => new Intl.ListFormat(i18n.language, { type: "conjunction" }).format(refs);
  return (
    <Modal title={t(unseen.length ? "cases.unseen_title" : "cases.joined_title")} onClose={onClose} footer={<>
      <button className="btn" type="button" disabled={pending} onClick={onApprove}>{approveLabel}</button>
      <button className="btn primary" type="button" disabled={pending} onClick={onAnalyse}>{t("investigation.menu_case_verdict")}</button>
    </>}>
      {unseen.length > 0 && <p style={{ margin: 0 }}>
        {t("cases.unseen_text", { count: unseen.length, refs: list(unseen), outcome: outcome ? t(`outcome.${outcome}`) : "" })}</p>}
      {later.length > 0 && <>
        <p style={{ margin: 0 }}>{t("cases.joined_text", { count: later.length, refs: list(later) })}</p>
        <p className="muted" style={{ margin: 0 }}>{t("cases.joined_open")}</p></>}
      <ErrorAlert error={error} />
    </Modal>
  );
}
