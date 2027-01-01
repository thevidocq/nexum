import { runTime } from "./investigation/steps";
import { Fragment, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Investigation, InvestigationStep, SourceUpdate } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { ModelLine, PromptLine } from "./investigation/ModelLine";
import { CheckAckDialog, CheckNotice } from "./investigation/VerdictCheck";
import { ContextNotice } from "./investigation/ContextNotice";
import { CitedText } from "../../components/Citations";
import { Markdown } from "../../components/Markdown";
import { Modal } from "../../components/Modal";
import { formatDateTime, formatDuration } from "../../i18n";
import type { InvestigationApi } from "./useInvestigation";
import { ApproveCaseDialog } from "../cases/ApproveCaseDialog";
import { alreadyConfirmed, caseHead, confirmedOpen, CaseComposition, pendingOf, undecidedOf, unsettledOf } from "../cases/CaseComposition";
import { CaseChanges } from "../cases/CaseChanges";
import { LinkedCases } from "../cases/LinkedCases";
import type { CaseDetail } from "../cases/api";
import { groupBy } from "../cases/chain";
import { SEVERITIES } from "../../components/AlarmBits";
import { useAuth } from "../../auth/AuthContext";

/** The verdict band under the alarm's title, on every tab: the latest investigation's proposed verdict and the
 *  analyst's decision on it (approve as proposed or edited, reject with a reason). It holds only what the decision
 *  needs: the answers to the questions sit under them in the classification and the evidence on its screening step.
 *  Closing the incident stays a separate action of the analyst. `scope`: the case's name and alarm count on
 *  a case page. `extra`: shown at the bottom of the band (the playbooks). `kase`: on a case page, the case, whose
 *  alarms to verify the approval confirms or takes out. */
export function VerdictCard({ run, inv, source, canDecide, scope, notice, failure, extra, changed, kase, inCase, steps, onStep, before }: {
  run: Investigation;
  inv: InvestigationApi;
  source: string;
  canDecide: boolean;
  scope?: string;
  /** A note beside the state (the occurrences of the series that came after the verdict). */
  notice?: string;
  /** The follow-up that failed after this verdict, which still stands. */
  failure?: ReactNode;
  extra?: ReactNode;
  /** The verdict changed after the analyst's request or rejection: what it was before. */
  changed?: string;
  kase?: CaseDetail;
  /** On the page of an alarm: the case it is in, named with a link; its alarms are chosen on its page. */
  inCase?: CaseDetail;
  /** The steps of the investigation, and where one is read. */
  steps: InvestigationStep[]; onStep: (seq: number) => void;
  /** Of a case analysed again: the analysis before, to compare. */
  before?: Investigation;
}) {
  // A failed source update can be sent again after the alarm is closed (approve, close, then the source refuses).
  const canResend = useAuth().can("alarm.handle");
  const { t } = useTranslation();
  const v = run.result?.verdict;
  const [mode, setMode] = useState<"view" | "edit">("view");
  const [comment, setComment] = useState(v?.source_update.comment ?? "");
  const [full, setFull] = useState(false);
  // A long comment shows its first lines, faded, until *Show all*; a short one shows whole, with no link.
  const box = useRef<HTMLDivElement>(null);
  const [long, setLong] = useState(false);
  useLayoutEffect(() => { if (box.current && !full) setLong(box.current.scrollHeight > box.current.clientHeight + 1); });
  const [rejecting, setRejecting] = useState(false);
  const [acking, setAcking] = useState<{ comment?: string; told: boolean } | null>(null);
  const [asking, setAsking] = useState<{ comment?: string } | null>(null);
  // The verdict of the case, on the page of its main alarm: it is read here and decided on the page of the case.
  const elsewhere = !kase && !!run.case_id;
  const superseded = run.review_state === "superseded";
  const open = !elsewhere && (run.review_state === "awaiting" || run.review_state === "needs_analyst");
  const decides = kase;
  const pending = decides && v && open ? pendingOf(decides, v) : [];
  // Only the analyst's changes are kept; every other alarm follows the verdict (linked: checked), so a case read
  // before the verdict linked its alarms never takes them out by mistake.
  const [overrides, setOverrides] = useState<Map<string, boolean>>(() => new Map());
  const chosen = new Set(pending.filter((p) => overrides.get(p.id) ?? p.linked).map((p) => p.id));
  if (!v) return null;
  // On the page of a case the severity it changes is the case's, the one in the bar above.
  const from = kase?.severity ?? v.severity?.from;
  const change = v.severity && (from === v.severity.to ? "confirmed" : SEVERITIES.indexOf(v.severity.to) < SEVERITIES.indexOf(from!) ? "raised" : "lowered");

  // Approved, and the case is still open with alarms that nobody decided: a new verdict decides them.
  const arrived = kase && run.review_state === "approved"
    ? kase.alarms.filter((a) => !a.duplicate_of && a.case_status === "to_verify" && a.id !== kase.main_alarm_id && a.state !== "closed") : [];

  const update = run.approved_update ?? v.source_update;
  const error = inv.approve.error ?? inv.reject.error ?? inv.resend.error;
  const note = !run.source_accepts_updates ? "investigation.note_no_updates"
    : run.source_update_policy === "never" ? "investigation.note_manual" : "investigation.approve_note";
  // With a case, the incidents the approval updates: the main alarm's, those the analyst put in it and the alarms it confirms.
  const others = decides ? [...alreadyConfirmed(decides), ...pending.filter((p) => chosen.has(p.id))] : [];
  const refs = [decides?.alarms.find((a) => a.id === decides.main_alarm_id)?.ref, ...others.map((a) => a.ref)].map((r) => r ?? "—");
  const toCase = note === "investigation.approve_note" && !!decides?.applies_verdict && refs.length > 1;
  // What the comment starts with: as it was sent or, before the approval, as it will be with the alarms chosen now.
  const head = open ? (toCase && decides ? caseHead(decides, others) : null) : run.approved_update?.head;
  const noteText = toCase && decides
    ? t(decides.one_source ? "investigation.approve_note_case" : "investigation.approve_note_case_sources",
      { n: refs.length, source, refs: refs.join(", ") })
    : t(note, { source });
  // What the approval closes: what it decides, with its outcome; nothing without one.
  const closes = !v.outcome ? "undetermined" : run.closes_on_approval ?? "off";
  const willClose = closes === "source" || closes === "nexum";
  const closing = t(`investigation.approve_closes_${closes}`, { count: decides?.applies_verdict ? 1 + chosen.size + confirmedOpen(decides).length : 1 });
  const undecided = decides ? undecidedOf(decides, pending, overrides) : [];
  // Those the verdict knows nothing of: a new analysis assesses them, so the approval asks first.
  const later = undecided.filter((p) => !p.assessed && !p.unproven);
  // Those it would close although nobody analysed them, or that their analysis found to be something else: it asks first too.
  const { unseen, different } = decides && willClose && v.outcome && decides.applies_verdict
    ? unsettledOf(decides, chosen, v.outcome) : { unseen: [], different: [] };
  const approveLabel = t(willClose && !undecided.length ? "investigation.approve_and_close" : "investigation.approve");
  const pct = Math.round(v.confidence * 100);
  // Block mode: a flagged verdict is approved only once the analyst confirms the issues were reviewed.
  const needsAck = v.check?.status === "issues" && v.check.mode === "block";
  // `told`: the window on the alarms it closes was shown (the server refuses the approval otherwise).
  const doApprove = (c: string | undefined, told: boolean, acknowledge = false) => inv.approve.mutate({ run, comment: c, acknowledge, alarmsSeen: told,
    // Only what the analyst changed: the others follow the verdict and the organization's guardrail.
    caseAlarms: pending.length ? [...chosen] : undefined,
    caseAlarmsOut: pending.length ? pending.filter((p) => overrides.get(p.id) === false).map((p) => p.id) : undefined },
    { onSuccess: () => { setMode("view"); setAcking(null); setAsking(null); } });
  const approveNow = (c?: string, told = false) => (needsAck ? setAcking({ comment: c, told }) : doApprove(c, told));
  const approveOrAsk = (c?: string) => (later.length || unseen.length || different.length ? setAsking({ comment: c }) : approveNow(c));
  const submitEdit = () => approveOrAsk(comment);

  return (
    <>
    {asking && <ApproveCaseDialog later={later.map((a) => a.ref ?? a.title)} unseen={unseen.map((a) => a.ref ?? a.title)}
      different={different} outcome={v.outcome} approveLabel={approveLabel} pending={inv.start.isPending || inv.approve.isPending} error={inv.start.error ?? inv.approve.error}
      onClose={() => { inv.start.reset(); inv.approve.reset(); setAsking(null); }}
      onApprove={() => { if (needsAck) setAsking(null); approveNow(asking.comment, true); }}
      onAnalyse={() => inv.start.mutate(undefined, { onSuccess: () => setAsking(null) })} />}
    {acking && <CheckAckDialog count={v.check?.issues.length ?? 0} pending={inv.approve.isPending} error={inv.approve.error}
      onClose={() => { inv.approve.reset(); setAcking(null); }} onConfirm={() => doApprove(acking.comment, acking.told, true)} />}
    {rejecting && <RejectDialog source={source} pending={inv.reject.isPending} error={inv.reject.error} onClose={() => { inv.reject.reset(); setRejecting(false); }}
      onSubmit={(reason, again) => inv.reject.mutate({ run, reason, again }, { onSuccess: () => setRejecting(false) })} />}
    <section className="vband verdict" aria-label={t("investigation.verdict_title")}>
      <div className="vband-top">
        <div className="vband-main vband-head">
          <div className="vband-label">
            {scope ? t("investigation.verdict_of_case", { scope }) : t("investigation.verdict_title")}
            <span className="sep">·</span>{t(`investigation.review_${elsewhere && run.review_state !== "approved" ? "in_case" : run.review_state}`)}
          </div>
          <div className="vband-verdict">
            <span className={`vband-outcome ${v.outcome ?? "undetermined"}`}>{v.outcome ? t(`outcome.${v.outcome}`) : t("investigation.undetermined")}</span>
            <span className="confidence">
              <span className="bar"><span style={{ width: `${pct}%` }} /></span>
              {t("investigation.confidence", { n: pct })}
            </span>
            {(v.questions?.length ?? 0) > 0 && (
              <span className="muted">{t("investigation.questions_done", { done: answered(v), total: v.questions!.length })}</span>
            )}
          </div>
          {run.finished_at && (
            <div className="vband-time">{t("investigation.completed_at")} <time dateTime={run.finished_at}>{formatDateTime(run.finished_at)}</time>
              {runTime(run) !== null && <span>{t("investigation.duration", { time: formatDuration(runTime(run)) })}</span>}
            </div>
          )}
        </div>
        <div className="vband-main vband-body">
          {(v.category || v.severity || inCase) && (
            <div className="kv-pair vband-facts">
              {v.category && <div><span className="k">{t("investigation.kv_category")}</span><span className="v">
                {v.reclassification_reason && v.initial_category && v.initial_category !== v.category
                  ? `${t(`category.${v.initial_category}`)} → ${t(`category.${v.category}`)}` : t(`category.${v.category}`)}</span></div>}
              {v.severity && <div><span className="k">{t("investigation.kv_severity")}</span><span className="v">
                {from === v.severity.to ? t(`severity.${v.severity.to}`) : `${t(`severity.${from!}`)} → ${t(`severity.${v.severity.to}`)}`}
                <span className={`sev-change ${change}`}> · {t(`investigation.severity_${change!}`)}</span></span></div>}
              {inCase && <div className="fact-case"><span className="k">{t("investigation.kv_case")}</span><span className="v">
                <Link className="mono" to={`/cases/${inCase.id}`}>{inCase.ref}</Link> · {t("cases.alarms_n", { count: inCase.alarm_count })}</span></div>}
            </div>
          )}
          <p className="vband-summary"><CitedText text={v.summary} /></p>
          {changed && <div className="vband-changed">{changed}</div>}
          {kase && open && before && <CaseChanges kase={kase} before={before} now={run} />}
          {notice && <div className="vband-notice">{notice}</div>}
          {failure}
          {!!v.rules?.length && <div className="vband-why"><div><span className="k">{t("investigation.why_rules", { count: v.rules.length })}</span> {v.rules.join(", ")}</div></div>}
          {kase && open && <CaseComposition kase={kase} verdict={v} pending={pending} chosen={chosen} readOnly={!canDecide} closes={willClose} steps={steps} onStep={onStep}
            onRedo={() => inv.start.mutate(undefined)} redoing={inv.start.isPending}
            onToggle={(id, on) => setOverrides((m) => {
              const next = new Map(m);
              // Back as the verdict has it: no choice of the analyst.
              if (pending.find((p) => p.id === id)?.linked === on) next.delete(id); else next.set(id, on);
              return next;
            })} />}
          {kase && !open && <LinkedCases kase={kase} canWrite={canDecide} />}
          {mode === "view" && (
            <div className="vband-update">
              <div className="vband-update-title">{t(run.review_state === "approved" ? "investigation.approved_update_title" : "investigation.update_title", { source })}</div>
              {update.comment.trim() ? <>
                <div ref={box} className={`comment-box md${full ? "" : " clamp"}${long && !full ? " faded" : ""}`}><Markdown text={head ? `${head}\n\n${update.comment}` : update.comment} /></div>
                {(long || full) && <button type="button" className="link-btn" onClick={() => setFull((f) => !f)}>{t(full ? "common.show_less" : "common.show_all")}</button>}
              </> : <span className="warn-text">{t("investigation.comment_missing")}</span>}
              {run.review_state !== "in_case" && !elsewhere && !superseded && <SendState run={run} source={source} />}
            </div>
          )}
          {arrived.length > 0 && (
            <div className="vband-lost" role="status">
              <div>{t("cases.arrived_after_approval", { count: arrived.length, refs: arrived.map((a) => a.ref ?? a.title).join(", ") })}</div>
              {canDecide && <button className="btn" type="button" disabled={inv.start.isPending} onClick={() => inv.start.mutate(undefined)}>
                {t("investigation.menu_case_verdict")}</button>}
            </div>
          )}
          <ModelLine runs={[run]} prompts={false} />
          <details className="vband-more">
            <summary>{t("investigation.verdict_details")}{v.check?.status === "issues" && <span className="warn-text"> · {t("investigation.check_issues", { count: v.check.issues.length })}</span>}</summary>
            {(v.reclassification_reason || v.severity?.reason) && (
              <div className="vband-why">
                {v.reclassification_reason && <div><span className="k">{t("investigation.why_category")}</span> <CitedText text={v.reclassification_reason} /></div>}
                {v.severity?.reason && <div><span className="k">{t("investigation.why_severity")}</span> <CitedText text={v.severity.reason} /></div>}
                {(v.severity?.incidents?.length ?? 0) > 0 && <div><span className="k">{t("investigation.raised_by")}</span> {v.severity!.incidents!.map((x, i) => (
                  <Fragment key={x.alarm_id}>{i > 0 && " · "}<Link to={`/alarms/${x.alarm_id}`}>{x.ref && <span className="mono">{x.ref}</span>} {x.title}</Link></Fragment>))}</div>}
              </div>
            )}
            <ContextNotice result={run.result} />
            <CheckNotice check={v.check} />
            <PromptLine runs={[run]} />
          </details>
        </div>
        <div className="vband-actions">
          {superseded && kase && canDecide && <button className="btn primary" type="button" disabled={inv.start.isPending}
            onClick={() => inv.start.mutate(undefined)}>{t("investigation.menu_case_verdict")}</button>}
          {open && canDecide && mode === "view" && <>
            <button className="btn" type="button" onClick={() => setRejecting(true)}>{t("investigation.reject")}</button>
            <button className="btn" type="button" onClick={() => setMode("edit")}>{t("investigation.edit")}</button>
            <button className="btn primary" type="button" disabled={inv.approve.isPending}
              onClick={() => (update.comment.trim() ? approveOrAsk() : setMode("edit"))}>{approveLabel}</button>
          </>}
          {run.source_updates.some((u) => u.status === "dead") && canResend && (
            <button className="btn" type="button" disabled={inv.resend.isPending}
              onClick={() => inv.resend.mutate(run.source_updates.filter((u) => u.status === "dead"))}>{t("investigation.send_again")}</button>
          )}
        </div>
      </div>
      <ErrorAlert error={error} />
      {mode === "edit" && (
        <Section title={t(run.review_state === "approved" ? "investigation.approved_update_title" : "investigation.update_title", { source })}
          count={t("investigation.update_hint")} className="verdict-update">
          {head && <div className="md comment-head"><Markdown text={head} /></div>}
          <label className="field"><span>{t("investigation.comment_label")}</span>
            <textarea className="input" rows={16} value={comment} onChange={(e) => setComment(e.target.value)} /></label>
        </Section>
      )}
      <div className="verdict-foot">
        {superseded ? <span className="muted">{t("investigation.superseded")}</span>
          : elsewhere && inCase ? <span className="muted">{t("investigation.decided_on_case")} <Link className="mono" to={`/cases/${inCase.id}`}>{inCase.ref}</Link></span>
          : run.review_state === "in_case" ? <span className="muted">{t("investigation.decided_in_case")}</span>
          : open ? <span className="muted">{noteText} {closing}</span>
          : <span className="muted">{t(run.review_state === "approved" ? "investigation.approved_by" : "investigation.rejected_by",
              { who: run.approved_update?.automatic ? t("investigation.by_policy") : run.reviewed_label ?? "—", when: formatDateTime(run.reviewed_at) })}
            {run.review_state === "approved" && run.approved_update?.edited && <> · {t("investigation.edited")}</>}
            {run.review_reason && <> · {run.review_reason}</>}</span>}
        {open && canDecide && mode === "edit" && (
          <div className="actions">
            <button className="btn" type="button" onClick={() => setMode("view")}>{t("common.cancel")}</button>
            <button className="btn primary" type="button" disabled={inv.approve.isPending || !comment.trim()} onClick={submitEdit}>
              {approveLabel}</button>
          </div>
        )}
      </div>
      {extra}
    </section>
    </>
  );
}

/** Where the approved update stands at the source: not sent, sending, sent, or not sent (dead letter). Of a case, which
 *  sends it to each of its alarms: how many have it, and those that do not, by reason. */
function SendState({ run, source }: { run: Investigation; source: string }) {
  const { t } = useTranslation();
  const all = run.source_updates;
  if (!all.length) return <span className="send-state muted">{t("investigation.nothing_sent", { source })}</span>;
  const refs = (list: SourceUpdate[]) => (all.length > 1 ? ` (${list.map((u) => u.ref ?? "—").join(", ")})` : "");
  const sent = all.filter((u) => u.status === "sent");
  const going = all.filter((u) => u.status === "pending" || u.status === "sending");
  const dead = groupBy(all.filter((u) => u.status === "dead"), (u) => u.last_error_code ?? "");
  const attempts = Math.max(0, ...going.map((u) => u.attempts));
  return <>
    {sent.length > 0 && <span className="send-state sent">{all.length > 1
      ? t("investigation.sent_of", { source, sent: sent.length, count: all.length })
      : t("investigation.sent", { source, when: formatDateTime(sent[0].sent_at) })}</span>}
    {going.length > 0 && <span className="send-state muted">{t(attempts > 0 ? "investigation.retrying" : "investigation.sending", { source, n: attempts })}{refs(going)}</span>}
    {[...dead].map(([code, list]) => <span key={code} className="send-state dead">
      {t("investigation.not_sent", { source, code: t(`errors.${code}`, { defaultValue: code }) })}{refs(list)}</span>)}
  </>;
}

/** Questions of the classification the investigation answered (confirmed or ruled out). */
function answered(v: { questions?: { status: string }[] }): number {
  return (v.questions ?? []).filter((q) => q.status === "confirmed" || q.status === "ruled_out").length;
}

/** A titled section of the verdict card. */
function Section({ title, count, className, children }: { title: string; count?: string; className?: string; children: ReactNode }) {
  return (
    <section className={`verdict-sec ${className ?? ""}`}>
      <div className="verdict-sec-head">{title}{count && <span className="count">{count}</span>}</div>
      <div className="verdict-sec-body">{children}</div>
    </section>
  );
}

/** Reject the verdict, with the reason. Nothing goes to the source. With *Start a new investigation* (on by default)
 *  the investigation continues with the reason, which the AI verifies. */
function RejectDialog({ source, pending, error, onSubmit, onClose }: {
  source: string; pending: boolean; error: unknown; onSubmit: (reason: string, again: boolean) => void; onClose: () => void;
}) {
  const { t } = useTranslation();
  const [reason, setReason] = useState("");
  const [again, setAgain] = useState(true);
  return (
    <Modal title={t("investigation.reject_title")} onClose={onClose} footer={<>
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="submit" form="reject-form" disabled={pending || !reason.trim()}>{t("investigation.confirm_reject")}</button>
    </>}>
      <form id="reject-form" onSubmit={(e) => { e.preventDefault(); onSubmit(reason.trim(), again); }} style={{ display: "contents" }}>
        <ErrorAlert error={error} />
        <p className="muted" style={{ margin: 0 }}>{t("investigation.reject_intro", { source })}</p>
        <label className="field">
          <span>{t("investigation.reject_reason")}</span>
          <textarea className="input" rows={4} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder={t("investigation.reject_placeholder")} />
        </label>
        <label className="check"><input type="checkbox" checked={again} onChange={(e) => setAgain(e.target.checked)} /> {t("investigation.reject_again")}</label>
      </form>
    </Modal>
  );
}
