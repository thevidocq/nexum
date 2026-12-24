import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "../../api/client";
import type { GuardrailRule, GuardrailsView, RuleAction, RuleCondition, RuleField, RuleOperator, RulePreview } from "../../api/types";
import { ErrorAlert, useErrorText, useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { formatNumber } from "../../i18n";
import { Toggle } from "../ai/SettingsLayout";
import { AlarmLine } from "./lists";
import { ACTIONS, CHOICES, FIELDS, joinValues, splitValues } from "./rules";

/** A condition being written: its values as typed, so that a comma can be typed. */
interface Draft { id: number; field: RuleField; op: RuleOperator; text: string; chosen: string[] }
/** Errors that mean the page shows something no longer so: it is read again. */
export const RELOAD = new Set(["version_conflict", "guardrail_not_found"]);
let nextId = 0;
const draftOf = (c?: RuleCondition): Draft => ({ id: nextId++, field: c?.field ?? "host", op: c?.op ?? "one_of",
  text: c && !CHOICES[c.field] ? joinValues(c.field, c.values) : "", chosen: c && CHOICES[c.field] ? c.values : [] });
const conditionOf = (d: Draft): RuleCondition => ({ field: d.field, op: d.op,
  values: CHOICES[d.field] ? d.chosen : splitValues(d.field, d.text) });

/** A rule of the organization, new or being changed: name, when, then, and how many alarms it would have touched. */
export function RuleForm({ rule, endpoint, onClose, onSaved, more, stale }: {
  rule?: GuardrailRule; endpoint: string; onClose: () => void; onSaved: (v: GuardrailsView) => void; more?: ReactNode;
  /** Said in place of the error when the rule was changed by someone else: nothing is saved until it is read again. */
  stale?: ReactNode;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const base = endpoint.replace(/\/guardrails$/, "/guardrail-rules");
  const [name, setName] = useState(rule?.name ?? "");
  const [enabled, setEnabled] = useState(rule?.enabled ?? true);
  const [drafts, setDrafts] = useState<Draft[]>(() => (rule ? rule.conditions.map(draftOf) : [draftOf()]));
  const [actions, setActions] = useState<RuleAction[]>(rule?.actions ?? [{ type: "analyst" }]);
  const conditions = drafts.map(conditionOf);
  const complete = conditions.every((c) => c.values.length > 0);
  // The outcome exists only after the investigation: such a rule can only leave the decision to an analyst.
  const onOutcome = conditions.some((c) => c.field === "outcome");
  const then: RuleAction[] = onOutcome ? [{ type: "analyst" }] : actions;

  const sending = useRef(false);  // a double click sends once
  const save = useMutation({
    mutationFn: () => {
      const body = { name, conditions, actions: then };
      return rule ? api.patch<GuardrailsView>(`${base}/${rule.id}`, { ...body, version: rule.version, enabled })
        : api.post<GuardrailsView>(base, body);
    },
    onSuccess: (v) => { onSaved(v); toast.success(t("common.saved")); },
    onError: (e) => { if (e instanceof ApiError && RELOAD.has(e.code)) void qc.invalidateQueries({ queryKey: ["guardrails", endpoint] }); },
    onSettled: () => { sending.current = false; },
  });
  useEffect(() => { if (save.isError) save.reset(); }, [name, JSON.stringify(conditions), JSON.stringify(actions)]);  // eslint-disable-line react-hooks/exhaustive-deps
  const set = (id: number, patch: Partial<Draft>) => setDrafts((all) => all.map((d) => (d.id === id ? { ...d, ...patch } : d)));
  const setAction = (i: number, a: RuleAction) => setActions((all) => all.map((x, n) => (n === i ? a : x)));
  const free = ACTIONS.filter((a) => !then.some((x) => x.type === a));

  return (
    <form className="g-rule" onSubmit={(e: FormEvent) => {
      e.preventDefault();
      if (sending.current) return;
      sending.current = true;
      save.mutate();
    }}>
      <div className="g-rule-name">
        <label className="field"><span>{t("guardrails.rule.name")}</span>
          <input className="input" value={name} maxLength={120} placeholder={t("guardrails.rule.name_example")} autoFocus={!rule}
            onChange={(e) => setName(e.target.value)} /></label>
        {rule && <Toggle label={t("common.enabled")} checked={enabled} onChange={setEnabled} />}
      </div>
      <div className="g-rule-body">
        <fieldset>
          <legend>{t("guardrails.rule.when")}</legend>
          {drafts.map((d) => (
            <Condition key={d.id} draft={d} removable={drafts.length > 1} onChange={(p) => set(d.id, p)}
              onRemove={() => setDrafts((all) => all.filter((x) => x.id !== d.id))} />
          ))}
          {drafts.length < 10 && <button type="button" className="link-btn" onClick={() => setDrafts((all) => [...all, draftOf()])}>{t("guardrails.rule.add_condition")}</button>}
        </fieldset>
        <fieldset>
          <legend>{t("guardrails.rule.then")}</legend>
          {then.map((a, i) => (
            <div key={a.type} className={then.length > 1 ? "g-rule-action removable" : "g-rule-action"}>
              <select className="input" aria-label={t("guardrails.rule.then")} value={a.type} disabled={onOutcome}
                onChange={(e) => { const type = e.target.value as RuleAction["type"]; setAction(i, type === "min_severity" ? { type, value: "high" } : { type }); }}>
                {ACTIONS.filter((x) => x === a.type || free.includes(x)).map((x) => <option key={x} value={x}>{t(`guardrails.rule.action.${x}`)}</option>)}
              </select>
              {a.type === "min_severity" && (
                <select className="input" aria-label={t("guardrails.rule.severity")} value={a.value ?? "high"}
                  onChange={(e) => setAction(i, { ...a, value: e.target.value })}>
                  {CHOICES.severity!.filter((s) => s !== "low").map((s) => <option key={s} value={s}>{t(`severity.${s}`)}</option>)}
                </select>
              )}
              {then.length > 1 && <Remove onClick={() => setActions((all) => all.filter((_, n) => n !== i))} />}
            </div>
          ))}
          {onOutcome ? <p className="g-note">{t("guardrails.rule.outcome_only")}</p> : free.length > 0 && (
            <button type="button" className="link-btn" onClick={() => setActions((all) => [...all,
              free[0] === "min_severity" ? { type: free[0], value: "high" } : { type: free[0] }])}>{t("guardrails.rule.add_action")}</button>
          )}
        </fieldset>
      </div>
      {stale || <ErrorAlert error={save.error} />}
      <Preview endpoint={`${base}/preview`} conditions={conditions} complete={complete} left={more}>
        <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
        <button type="submit" className="btn primary" disabled={save.isPending || !!stale || !complete || !name.trim()}>
          {t(rule ? "common.save" : "guardrails.rule.create")}</button>
      </Preview>
    </form>
  );
}

function Condition({ draft: d, removable, onChange, onRemove }: {
  draft: Draft; removable: boolean; onChange: (p: Partial<Draft>) => void; onRemove: () => void;
}) {
  const { t } = useTranslation();
  const choices = CHOICES[d.field];
  return (
    <div className={removable ? "g-rule-cond removable" : "g-rule-cond"}>
      <select className="input" aria-label={t("guardrails.rule.when")} value={d.field}
        onChange={(e) => { const field = e.target.value as RuleField; onChange({ field, op: FIELDS[field].includes(d.op) ? d.op : "one_of", chosen: [] }); }}>
        {(Object.keys(FIELDS) as RuleField[]).map((f) => <option key={f} value={f}>{t(`guardrails.rule.field.${f}`)}</option>)}
      </select>
      <select className="input" aria-label={t(`guardrails.rule.field.${d.field}`)} value={d.op} disabled={FIELDS[d.field].length === 1}
        onChange={(e) => onChange({ op: e.target.value as RuleOperator })}>
        {FIELDS[d.field].map((o) => <option key={o} value={o}>{t(`guardrails.rule.op.${o}`)}</option>)}
      </select>
      {choices ? (
        <div className="check-row g-rule-values">
          {choices.map((v) => (
            <label key={v} className="check"><input type="checkbox" checked={d.chosen.includes(v)}
              onChange={(e) => onChange({ chosen: e.target.checked ? [...d.chosen, v] : d.chosen.filter((x) => x !== v) })} /> {t(`${d.field}.${v}`)}</label>
          ))}
        </div>
      ) : (
        <input className="input g-rule-values" aria-label={t(`guardrails.rule.values.${d.field}`)} placeholder={t(`guardrails.rule.values.${d.field}`)}
          value={d.text} onChange={(e) => onChange({ text: e.target.value })} />
      )}
      {removable && <Remove onClick={onRemove} />}
    </div>
  );
}

function Remove({ onClick }: { onClick: () => void }) {
  const { t } = useTranslation();
  return <button type="button" className="icon-btn" aria-label={t("guardrails.rule.remove")} title={t("guardrails.rule.remove")} onClick={onClick}><Icon name="x" /></button>;
}

/** The foot of the form: how many alarms of the last 30 days the conditions match, which ones on a click, the buttons. */
function Preview({ endpoint, conditions, complete, left, children }: {
  endpoint: string; conditions: RuleCondition[]; complete: boolean; left?: ReactNode; children: ReactNode;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const typed = JSON.stringify(conditions);
  const [asked, setAsked] = useState(typed);
  useEffect(() => { const id = setTimeout(() => setAsked(typed), 400); return () => clearTimeout(id); }, [typed]);
  const q = useQuery({ queryKey: ["guardrail-rule-preview", endpoint, asked], enabled: complete && asked === typed, retry: false, placeholderData: keepPreviousData,
    queryFn: () => api.post<RulePreview>(endpoint, { conditions: JSON.parse(asked) }) });
  const errorText = useErrorText();
  const waiting = asked !== typed || q.isFetching;
  const error = complete && !waiting ? q.error : null;
  const found = complete && !error ? q.data : undefined;
  return (
    <>
      {open && !!found?.count && (
        <div className="g-rule-found">
          {found.alarms.map((a) => <AlarmLine key={a.alarm_id} alarm={a} />)}
          {found.count > found.alarms.length && <p className="g-note">{t("guardrails.rule.preview_more", { n: found.alarms.length })}</p>}
        </div>
      )}
      <div className="g-rule-foot">
        {left}
        <span className={waiting ? "g-note waiting" : "g-note"} aria-live="polite">
          {error && <span className="warn-text">{errorText(error)}</span>}
          {found && (found.count ? <>{t("guardrails.rule.preview")}{" "}
            <button type="button" className="link-btn" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
              {t("guardrails.rule.preview_n", { count: found.count, n: formatNumber(found.count) })}</button></>
            : t("guardrails.rule.preview_none"))}
        </span>
        {children}
      </div>
    </>
  );
}
