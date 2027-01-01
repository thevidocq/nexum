import { Fragment, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { InvestigationStep, Outcome, Verdict } from "../../api/types";
import { SeverityLabel } from "../../components/AlarmBits";
import { Tree, TreeNode } from "../../components/Tree";
import { usePhone } from "../../components/usePhone";
import { LinkedCases } from "./LinkedCases";
import type { CaseAlarm, CaseDetail } from "./api";
import { formatDateTime } from "../../i18n";
import { useDetach } from "./useDetach";

/** The alarms of a case still to verify, as the investigation assessed them. */
export interface Pending { id: string; ref: string | null; title: string; linked: boolean; role: string | null; assessed: boolean; reason: string | null;
  /** What its own investigation concluded, if it had one. */
  own: { outcome: Outcome | null; confidence: number | null } | null;
  /** The steps that show its tie with the attack. */
  proof: number[];
  /** The agent linked it and no step shows the tie; `why`: what the check of the verdict found. */
  unproven: { why: string | null } | null }

export function pendingOf(kase: CaseDetail, verdict: Verdict): Pending[] {
  const linked = new Map((verdict.chain?.alarms ?? []).map((x) => [x.alarm_id, x.role]));
  const unproven = new Map((verdict.chain?.unproven ?? []).map((x) => [x.alarm_id, { why: x.why || null }]));
  const proof = new Map((verdict.chain?.alarms ?? []).map((x) => [x.alarm_id, x.steps ?? []]));
  const reasons = new Map([...(verdict.chain?.alarms ?? []), ...(verdict.chain?.unproven ?? []), ...(verdict.chain?.left_out ?? [])].map((x) => [x.alarm_id, x.reason || null]));
  // One of another case that the verdict left out, whose case was merged since, is decided too (backend: `assessed.decided`).
  const assessed = new Set([...(verdict.chain?.assessed ?? []), ...(verdict.chain?.left_out ?? []).map((x) => x.alarm_id)]);
  return kase.alarms.filter((a) => !a.duplicate_of && a.case_status === "to_verify" && a.id !== kase.main_alarm_id)
    .map((a) => ({ id: a.id, ref: a.ref, title: a.title, linked: linked.has(a.id), role: linked.get(a.id) || null,
      assessed: assessed.has(a.id), reason: reasons.get(a.id) ?? null,
      own: a.investigation?.status === "succeeded" ? a.investigation : null,
      proof: proof.get(a.id) ?? [], unproven: unproven.get(a.id) ?? null }));
}

/** Those the approval leaves in the case without deciding them, so that the case stays open: not assessed by the verdict
 *  (they arrived after it), or left out where the organization keeps those in it. `overrides`: the analyst's changes. */
export function undecidedOf(kase: Pick<CaseDetail, "drops_left_out">, pending: Pending[], overrides: ReadonlyMap<string, boolean>): Pending[] {
  return pending.filter((p) => overrides.has(p.id) ? false : !p.linked && !(p.assessed && kase.drops_left_out));
}

/** Of the other alarms the approval closes with `outcome`: those nobody analysed and those whose own analysis found something
 *  else (backend: `app.cases.coverage`). `chosen`: those to verify that it confirms. */
export function unsettledOf(kase: CaseDetail, chosen: ReadonlySet<string>, outcome: Outcome): { unseen: CaseAlarm[]; different: CaseAlarm[] } {
  const closed = [...confirmedOpen(kase), ...kase.alarms.filter((a) => chosen.has(a.id))];
  return { unseen: closed.filter((a) => a.not_analysed), different: closed.filter((a) => a.found && a.found.outcome !== outcome) };
}

const ATTACK: Outcome = "true_positive_malicious";

/** The first line Nexum puts on a comment sent to several incidents of a case (backend: `case_head`), as it will be with
 *  the alarms chosen now: the main one, then the others by number. */
export function caseHead(kase: CaseDetail, others: { ref: string | null; title: string }[]): string {
  const name = (a: { ref: string | null; title: string }) => a.ref ?? a.title;
  const main = kase.alarms.find((a) => a.id === kase.main_alarm_id);
  const rest = others.map(name).sort((a, b) => a.length - b.length || a.localeCompare(b));
  return `**Nexum ${kase.ref}** · ${[...(main ? [name(main)] : []), ...rest].join(", ")}`;
}

/** The case's other alarms already confirmed and still open: the approval closes them with it. */
export function confirmedOpen(kase: CaseDetail) {
  return kase.alarms.filter((a) => !a.duplicate_of && a.case_status === "confirmed" && a.id !== kase.main_alarm_id && a.state !== "closed");
}

/** Those an analyst put in the case, confirmed from the start: the approval updates them too, unless they had their own. */
export const alreadyConfirmed = (kase: CaseDetail) => confirmedOpen(kase).filter((a) => !a.source_updated);

/** What each alarm of the case is for the verdict: of its attack, something else, or not assessed (it arrived after). */
export type Part = "same" | "other" | "later";

export function partsOf(kase: CaseDetail, pending: Pending[]): [Part, CaseAlarm[]][] {
  const by = new Map(pending.map((p) => [p.id, p]));
  const part = (a: CaseAlarm): Part => { const p = by.get(a.id); return !p || p.linked ? "same" : p.assessed ? "other" : "later"; };
  // The main threat first, then in time order.
  const alarms = kase.alarms.filter((a) => !a.duplicate_of && a.state !== "closed").sort((a, b) =>
    Number(b.id === kase.main_alarm_id) - Number(a.id === kase.main_alarm_id) || Date.parse(a.first_event_at) - Date.parse(b.first_event_at));
  return (["same", "other", "later"] as Part[]).map((x): [Part, CaseAlarm[]] => [x, alarms.filter((a) => part(a) === x)]).filter(([, list]) => list.length > 0);
}

/** The case in one tree: its alarms by what the verdict says they are, each part with what the approval does with it, then
 *  the other cases tied to it. Only the attack is open at first. Those to verify are checked as the investigation proposes:
 *  approving confirms the checked ones; the assessed ones left unchecked leave the case (`drops_left_out`; else only those
 *  the analyst unchecks), the others stay in it. */
export function CaseComposition({ kase, verdict, pending, chosen, onToggle, readOnly, closes, onRedo, redoing, steps, onStep }: {
  kase: CaseDetail; verdict: Verdict; pending: Pending[]; chosen: Set<string>; onToggle: (id: string, on: boolean) => void;
  readOnly: boolean; onRedo: () => void; redoing: boolean;
  /** The approval closes the alarms: not without an outcome, nor when the organization leaves it to the analyst. */
  closes: boolean;
  /** Those of the investigation, and where one is read: the proof of each link. */
  steps: InvestigationStep[]; onStep: (seq: number) => void;
}) {
  const { t } = useTranslation();
  const comment = verdict.source_update.comment;
  const by = new Map(pending.map((p) => [p.id, p]));
  const attack = verdict.outcome === ATTACK;  // what turned out to be legitimate is not called an attack
  const title: Record<Part, string> = { same: t("cases.part_same"), other: t("cases.part_other"), later: t("cases.part_later") };
  const effect = (part: Part, count: number) => part === "same" ? t(closes ? "cases.effect_same" : "cases.effect_open", { count })
    : part === "other" && kase.drops_left_out ? t("cases.effect_leave", { count }) : t("cases.effect_stay", { count });
  return (
    <div className="linked composition">
      <h3 className="pgroup-h">{t("cases.composition")}</h3>
      <Tree>
        {partsOf(kase, pending).map(([part, list]) => (
          <TreeNode key={part} name={title[part]} open={part === "same"} className="top" row={<>
            <span className="tree-name strong">{title[part]} <i>{list.length}</i></span>
            <span className="tree-count">{effect(part, list.length)}</span></>}>
            {part === "later" && !readOnly && list.some((a) => !by.get(a.id)?.unproven) && <li className="tree-note">
              <button type="button" className="link-btn" disabled={redoing} onClick={onRedo}>{t("cases.assess_now")}</button></li>}
            {list.map((a) => {
              const p = by.get(a.id), main = a.id === kase.main_alarm_id;
              return <PartAlarm key={a.id} kase={kase} alarm={a} checked={p ? chosen.has(a.id) : true}
                onToggle={readOnly || !p ? undefined : () => onToggle(a.id, !chosen.has(a.id))} canTakeOut={part === "later" && !readOnly}
                reason={(main ? verdict.chain?.role : p?.reason ?? (p?.linked ? p.role : null)) || null}
                proof={p?.linked ? <Proof seqs={p.proof} steps={steps} onStep={onStep} /> : p?.unproven && <>
                  {p.unproven.why ?? t("cases.unproven_none")}{a.ref && comment.includes(a.ref) && <> {t("cases.unproven_in_comment")}</>}</>}
                note={p?.unproven ? t("cases.link_unproven") : main ? <b>{t(attack ? "cases.main_threat" : "cases.main_alarm")}</b> : part === "other" && p?.own?.outcome
                  ? <span className={p.own.outcome === ATTACK ? "danger-text" : undefined}>{t(`outcome.${p.own.outcome}`)} {Math.round((p.own.confidence ?? 0) * 100)}%</span> : null} />;
            })}
          </TreeNode>
        ))}
        <LinkedCases kase={kase} canWrite={!readOnly} node />
      </Tree>
    </div>
  );
}

/** The steps that show why an alarm is linked: each opens where it is read. */
function Proof({ seqs, steps, onStep }: { seqs: number[]; steps: InvestigationStep[]; onStep: (seq: number) => void }) {
  const { t } = useTranslation();
  const found = seqs.map((n) => steps.find((s) => s.seq === n)).filter((s) => s !== undefined);
  if (!found.length) return null;
  const what: Partial<Record<InvestigationStep["kind"], string>> = { query: t("investigation.action_query"), lookup: t("investigation.action_lookup"),
    context: t("investigation.action_mentis"), related: t("investigation.action_correlation") };
  return <>{t("cases.proof")} {found.map((s, i) => <Fragment key={s.seq}>{i > 0 && ", "}
    {s.kind === "analysis" ? <Link to={`/alarms/${s.data.alarm_id}?tab=investigation`}>{t("cases.proof_analysis", { ref: s.data.ref ?? s.data.title })}</Link>
      : <button type="button" className="link-btn" onClick={() => onStep(s.seq)}>{t("cases.proof_step", { n: s.seq, what: what[s.kind] ?? "" })}</button>}
  </Fragment>)}</>;
}

/** An alarm of a part. Opened: why it is there and, on a phone, what the row has no room for. */
function PartAlarm({ kase, alarm: a, checked, onToggle, canTakeOut, reason, note, proof }: {
  kase: CaseDetail; alarm: CaseAlarm; checked: boolean; onToggle?: () => void; canTakeOut: boolean; reason: string | null; note: ReactNode; proof?: ReactNode;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const { busy, detach } = useDetach(kase);
  const again = kase.alarms.filter((d) => d.duplicate_of?.id === a.id).length;
  const more = [phone && note, phone && formatDateTime(a.first_event_at), again > 0 && t("cases.plus_duplicates", { count: again }),
    canTakeOut && <button type="button" className="link-btn" disabled={busy} onClick={() => detach.mutate(a.id)}>{t("cases.detach")}</button>].filter(Boolean);
  return (
    <TreeNode name={`${a.ref ?? ""} ${a.title}`.trim()} row={<>
      <input type="checkbox" aria-label={a.ref ?? a.title} checked={checked} disabled={!onToggle} onClick={(e) => e.stopPropagation()} onChange={onToggle} />
      <SeverityLabel severity={a.severity} />
      <Link className="mono tree-id" to={`/alarms/${a.id}`}>{a.ref ?? "—"}</Link>
      <Link className="tree-name" to={`/alarms/${a.id}`} title={a.title}>{a.title}</Link>
      {!phone && <><span className="tree-count">{note}</span><span className="tree-time">{formatDateTime(a.first_event_at)}</span></>}</>}>
      {(reason || proof || more.length > 0) && <li className="tree-note">
        {reason && <p>{reason}</p>}
        {proof && <p className="muted">{proof}</p>}
        {more.length > 0 && <p className="muted">{more.map((x, i) => <Fragment key={i}>{i > 0 && " · "}{x}</Fragment>)}</p>}</li>}
    </TreeNode>
  );
}
