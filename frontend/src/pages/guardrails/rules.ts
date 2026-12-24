import type { TFunction } from "i18next";
import type { RuleAction, RuleCondition, RuleField, RuleOperator } from "../../api/types";

/** The fields a condition may read, with their operators (app/guardrails/matching.py). */
export const FIELDS: Record<RuleField, RuleOperator[]> = {
  host: ["one_of", "starts_with", "contains"], account: ["one_of", "starts_with", "contains"], ip: ["one_of"],
  detection: ["one_of", "starts_with", "contains"], severity: ["one_of"], outcome: ["one_of"],
};
export const ACTIONS: RuleAction["type"][] = ["analyst", "min_severity", "no_automatic", "no_duplicate"];
export const CHOICES: Partial<Record<RuleField, string[]>> = {
  severity: ["critical", "high", "medium", "low"],
  outcome: ["true_positive_malicious", "true_positive_authorized", "benign", "false_positive"],
};

/** The values of a condition named in the list; the others are counted. */
const SHOWN = 4;

/** A detection's name may hold a comma. */
const separator = (field: RuleField) => (field === "detection" ? ";" : ",");
export const splitValues = (field: RuleField, text: string) => text.split(separator(field)).map((v) => v.trim()).filter(Boolean);
export const joinValues = (field: RuleField, values: string[]) => values.join(`${separator(field)} `);

export function conditionsText(t: TFunction, conditions: RuleCondition[]): string {
  return conditions.map((c) => {
    const names = c.values.map((v) => (c.field === "severity" || c.field === "outcome" ? t(`${c.field}.${v}`) : v));
    const values = names.slice(0, SHOWN).join(", ") + (names.length > SHOWN ? ` +${names.length - SHOWN}` : "");
    return `${t(`guardrails.rule.field.${c.field}`)} ${t(`guardrails.rule.op.${c.op}`)} ${values}`;
  }).join(` ${t("guardrails.rule.and_")} `);
}

export function actionsText(t: TFunction, actions: RuleAction[]): string {
  return actions.map((a) => (a.type === "min_severity"
    ? t("guardrails.rule.min_severity", { severity: t(`severity.${a.value}`) }) : t(`guardrails.rule.action.${a.type}`))).join(" · ");
}
