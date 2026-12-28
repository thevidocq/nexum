import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Outcome, Verdict } from "../../api/types";
import { SeverityLabel } from "../../components/AlarmBits";
import type { CaseAlarm, CaseDetail } from "./api";
import { formatShort } from "./name";
import { useDetach } from "./useDetach";

/** The alarms of a case still to verify, as the investigation assessed them. */
export interface Pending { id: string; ref: string | null; title: string; linked: boolean; role: string | null; assessed: boolean; reason: string | null;
  /** What its own investigation concluded, if it had one. */
  own: { outcome: Outcome | null; confidence: number | null } | null }

export function pendingOf(kase: CaseDetail, verdict: Verdict): Pending[] {
  const linked = new Map((verdict.chain?.alarms ?? []).map((x) => [x.alarm_id, x.role]));
  const reasons = new Map([...(verdict.chain?.alarms ?? []), ...(verdict.chain?.left_out ?? [])].map((x) => [x.alarm_id, x.reason || null]));
  // One of another case that the verdict left out, whose case was merged since, is decided too (backend: `assessed.decided`).
  const assessed = new Set([...(verdict.chain?.assessed ?? []), ...(verdict.chain?.left_out ?? []).map((x) => x.alarm_id)]);
  return kase.alarms.filter((a) => !a.duplicate_of && a.case_status === "to_verify" && a.id !== kase.main_alarm_id)
    .map((a) => ({ id: a.id, ref: a.ref, title: a.title, linked: linked.has(a.id), role: linked.get(a.id) || null,
      assessed: assessed.has(a.id), reason: reasons.get(a.id) ?? null,
      own: a.investigation?.status === "succeeded" ? a.investigation : null }));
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

/** Of a long part, the alarms shown before *Show all*. */
const SHOWN = 4;

/** The alarms of the case, once, by what the verdict says they are; beside each part, what the approval does with it. Those
 *  to verify are checked as the investigation proposes: approving confirms the checked ones; the assessed ones left
 *  unchecked leave the case (`drops_left_out`; else only those the analyst unchecks), the others stay in it. */
export function CaseComposition({ kase, verdict, pending, chosen, onToggle, readOnly, onRedo, redoing }: {
  kase: CaseDetail; verdict: Verdict; pending: Pending[]; chosen: Set<string>; onToggle: (id: string, on: boolean) => void;
  readOnly: boolean; onRedo: () => void; redoing: boolean;
}) {
  const { t } = useTranslation();
  const { busy, detach } = useDetach(kase);
  const [all, setAll] = useState<Set<Part>>(() => new Set());
  const by = new Map(pending.map((p) => [p.id, p]));
  const attack = verdict.outcome === ATTACK;  // what turned out to be legitimate is not called an attack
  const title: Record<Part, string> = { same: t(attack ? "cases.part_same" : "cases.part_same_activity"), other: t("cases.part_other"), later: t("cases.part_later") };
  const effect = (part: Part, count: number) => part === "same" ? t("cases.effect_same", { count })
    : part === "other" && kase.drops_left_out ? t("cases.effect_leave", { count }) : t("cases.effect_stay", { count });
  return (
    <div className="case-parts">
      {partsOf(kase, pending).map(([part, list]) => {
        const shown = all.has(part) || list.length <= SHOWN + 1 ? list : list.slice(0, SHOWN);
        return (
          <section key={part} className={`case-part ${part}`}>
            <h3><span>{title[part]}<i>{list.length}</i></span><span className="effect">{effect(part, list.length)}
              {part === "later" && !readOnly && <button type="button" className="link-btn" disabled={redoing} onClick={onRedo}>{t("cases.assess_now")}</button>}</span></h3>
            <ul>
              {shown.map((a) => {
                const p = by.get(a.id), main = a.id === kase.main_alarm_id;
                const reason = main ? verdict.chain?.role : p?.reason ?? (p?.linked ? p.role : null);
                const again = kase.alarms.filter((d) => d.duplicate_of?.id === a.id).length;
                return (
                  <li key={a.id} className={reason ? "" : "bare"}>
                    <input type="checkbox" aria-label={a.ref ?? a.title} checked={p ? chosen.has(a.id) : true} disabled={readOnly || !p}
                      onChange={() => onToggle(a.id, !chosen.has(a.id))} />
                    <div className="what">
                      <Link to={`/alarms/${a.id}`}><span className="mono">{a.ref ?? "—"}</span> {a.title}</Link>
                      <div className="meta"><SeverityLabel severity={a.severity} /><span>{formatShort(a.first_event_at)}</span>
                        {main && <span className="is-main">{t(attack ? "cases.main_threat" : "cases.main_alarm")}</span>}
                        {again > 0 && <span>{t("cases.plus_duplicates", { count: again })}</span>}
                        {part === "other" && p?.own?.outcome && <span className={p.own.outcome === ATTACK ? "danger-text" : undefined}>
                          {t(`outcome.${p.own.outcome}`)} {Math.round((p.own.confidence ?? 0) * 100)}%</span>}</div>
                    </div>
                    {reason && <p>{reason}</p>}
                    {part === "later" && !readOnly && <button type="button" className="link-btn" disabled={busy} onClick={() => detach.mutate(a.id)}>{t("cases.detach")}</button>}
                  </li>
                );
              })}
            </ul>
            {shown.length < list.length && <button type="button" className="link-btn more" onClick={() => setAll((s) => new Set(s).add(part))}>
              {t("cases.show_all_alarms", { count: list.length })}</button>}
          </section>
        );
      })}
    </div>
  );
}
