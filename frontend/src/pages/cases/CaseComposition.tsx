import { useTranslation } from "react-i18next";
import type { Outcome, Verdict } from "../../api/types";
import type { CaseDetail } from "./api";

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

/** The attacks that the approval, as it stands, takes out of the case: another threat than the verdict's. `leaves`: whether
 *  an alarm not chosen leaves the case, or stays in it to verify. */
export const attacksLeftOut = (pending: Pending[], chosen: Set<string>, leaves: (p: Pending) => boolean) =>
  pending.filter((p) => !chosen.has(p.id) && leaves(p) && p.own?.outcome === ATTACK);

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

/** What the approval does to the case: one line per alarm to verify, checked as the investigation proposes (linked
 *  to the chain). Approving confirms the checked ones; the assessed ones left unchecked leave the case and never rejoin
 *  it automatically (`dropsLeftOut`; else only those the analyst unchecks); the ones it did not assess (arrived later, or more than it is given) stay to verify unless checked. */
export function CaseComposition({ pending, chosen, onToggle, readOnly, dropsLeftOut }: {
  pending: Pending[]; chosen: Set<string>; onToggle: (id: string, on: boolean) => void; readOnly: boolean; dropsLeftOut: boolean;
}) {
  const { t } = useTranslation();
  const flip = (id: string) => onToggle(id, !chosen.has(id));
  return (
    <div className="vband-update case-composition">
      <div className="vband-update-title">{t("cases.composition_title", { count: pending.length })}</div>
      <table className="case-tbl">
        <colgroup><col style={{ width: 36 }} /><col style={{ width: 70 }} /><col /><col className="c-assess" /></colgroup>
        <tbody>
          {pending.map((p) => (
            <tr key={p.id}>
              <td><input type="checkbox" aria-label={p.ref ?? p.title} checked={chosen.has(p.id)} disabled={readOnly}
                onChange={() => flip(p.id)} /></td>
              <td className="m">{p.ref ?? "—"}</td>
              <td>{p.title}</td>
              <td className="muted">{p.linked ? t("cases.assess_linked", { role: p.role || t("cases.assess_linked_norole") })
                : p.assessed ? t("cases.assess_not_linked") : t("cases.assess_later")}
                {!p.linked && p.own?.outcome && <> · <b className={p.own.outcome === ATTACK ? "danger-text" : undefined}>{t(`outcome.${p.own.outcome}`)} {Math.round((p.own.confidence ?? 0) * 100)}%</b></>}
                {p.reason && <div className="case-reason">{p.reason}</div>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="muted case-composition-note">{t(dropsLeftOut ? "cases.composition_note" : "cases.composition_note_kept")}</div>
    </div>
  );
}
