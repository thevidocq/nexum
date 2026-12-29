import { useTranslation } from "react-i18next";
import { ErrorAlert } from "../../components/Feedback";
import { Modal } from "../../components/Modal";

/** At the approval of a case with alarms its verdict was not given: a new analysis assesses them, or the approval of what
 *  the verdict decides, which leaves the case open. */
export function JoinedDialog({ refs, pending, error, onApprove, onAnalyse, onClose }: {
  refs: string[]; pending: boolean; error: unknown; onApprove: () => void; onAnalyse: () => void; onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  return (
    <Modal title={t("cases.joined_title")} onClose={onClose} footer={<>
      <button className="btn" type="button" disabled={pending} onClick={onApprove}>{t("investigation.approve")}</button>
      <button className="btn primary" type="button" disabled={pending} onClick={onAnalyse}>{t("investigation.menu_case_verdict")}</button>
    </>}>
      <p style={{ margin: 0 }}>{t("cases.joined_text", { count: refs.length, refs: new Intl.ListFormat(i18n.language, { type: "conjunction" }).format(refs) })}</p>
      <p className="muted" style={{ margin: 0 }}>{t("cases.joined_open")}</p>
      <ErrorAlert error={error} />
    </Modal>
  );
}
