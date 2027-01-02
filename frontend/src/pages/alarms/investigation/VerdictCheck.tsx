import { useTranslation } from "react-i18next";
import type { VerdictCheck } from "../../../api/types";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import { Modal } from "../../../components/Modal";

/** The verdict check under the verdict: a short line when it passed, a notice with its issues when it did not. */
export function CheckNotice({ check }: { check?: VerdictCheck }) {
  const { t } = useTranslation();
  if (!check) return null;
  // Not read by the checker: never "checked by" it.
  const unread = check.judge === "unavailable";
  const rulesOnly = [t("investigation.check_rules_only"), why(check.reason, t)].filter(Boolean).join(" ");
  const by = check.checker && !unread ? ` · ${t("investigation.check_by", { checker: check.checker })}` : "";
  if (check.status === "ok") {
    return (
      <div className={unread ? "ctx-warn inv-ctx" : "check-ok"} role={unread ? "note" : undefined}>
        <Icon name={unread ? "alert-triangle" : "check-circle"} size={14} />
        <div>{unread ? rulesOnly : t("investigation.check_ok")}
          {check.retried ? ` · ${t("investigation.check_retried")}` : ""}{by}<MinorIssues check={check} /></div></div>
    );
  }
  return (
    <div className="ctx-warn inv-ctx check-issues" role="note"><Icon name="alert-triangle" size={14} />
      <div>
        <p><b>{t("investigation.check_issues", { count: check.issues.length })}</b>
          {check.retried ? ` · ${t("investigation.check_retried")}` : ""}</p>
        <ul>{check.issues.map((i, n) => <li key={n}>{issueText(i, t)}{" "}
          <span className="muted">({i.level === 1 ? t("investigation.check_level_rule") : t("investigation.check_level_judge")})</span></li>)}
        </ul>
        <MinorIssues check={check} />
        {unread && <p className="muted">{rulesOnly}</p>}
        {check.checker && !unread && <p className="muted">{t("investigation.check_by", { checker: check.checker })}</p>}
      </div>
    </div>
  );
}

/** Why the checker gave no report; nothing on a check made before the reason was kept. */
function why(reason: string | undefined, t: T): string {
  if (!reason) return "";
  if (reason === "reply_truncated") return t("investigation.check_cut");
  if (reason === "no_report") return t("investigation.check_no_report");
  if (reason === "context_exceeded" || reason === "context_cut_by_server") return t("investigation.check_too_long");
  return t(`errors.${reason}`, { defaultValue: "" });
}

/** What the checker noted that could not change the decision: one line, opened on request. */
function MinorIssues({ check }: { check: VerdictCheck }) {
  const { t } = useTranslation();
  if (!check.minor?.length) return null;
  return (
    <details className="check-minor">
      <summary>{t("investigation.check_minor", { count: check.minor.length })}</summary>
      <ul>{check.minor.map((i, n) => <li key={n}>{i.text}</li>)}</ul>
    </details>
  );
}

type T = (key: string, opts?: Record<string, unknown>) => string;

function issueText(i: VerdictCheck["issues"][number], t: T): string {
  if (i.code === "unknown_value") return t("investigation.check_unknown_value", { value: i.value });
  if (i.code === "main_alarm_absent") return t("investigation.check_main_alarm_absent");
  if (i.code === "evidence_without_step") {
    const ns = i.ns ?? [i.n]; // verdicts checked earlier have one issue per piece of evidence
    return t("investigation.check_evidence_without_step", { list: ns.map((n) => `E${n}`).join(", ") });
  }
  if (i.code === "queries_waiting") return t("investigation.check_queries_waiting");
  if (i.code === "not_revised" || i.code === "not_finished") {
    const key = `investigation.check_${i.code}`;
    const [from, to] = i.ns ?? []; // the steps made after this verdict, when there are any
    return from === undefined ? t(key) : t(`${key}_${from === to ? "step" : "steps"}`, { from, to });
  }
  if (i.code === "unfinished") return [t("investigation.check_unfinished"), i.text].filter(Boolean).join(" ");
  if (i.code === "not_main_alarm") return [t("investigation.check_not_main_alarm"), i.text].filter(Boolean).join(" ");
  return i.text ?? "";
}

/** Block mode: approving a flagged verdict asks the analyst to confirm the issues were reviewed. */
export function CheckAckDialog({ count, pending, error, onConfirm, onClose }: {
  count: number; pending: boolean; error: unknown; onConfirm: () => void; onClose: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Modal title={t("investigation.check_ack_title")} onClose={onClose} footer={<>
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="button" disabled={pending} onClick={onConfirm}>{t("investigation.check_ack_confirm")}</button>
    </>}>
      <ErrorAlert error={error} />
      <p style={{ margin: 0 }}>{t("investigation.check_ack_text", { count })}</p>
    </Modal>
  );
}
