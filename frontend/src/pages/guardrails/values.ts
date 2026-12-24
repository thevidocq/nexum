import type { TFunction } from "i18next";
import type { Guardrail, GuardrailState } from "../../api/types";
import { formatNumber } from "../../i18n";

/** A count with its unit ("10 queries", "50%"). */
export const quantity = (t: TFunction, unit: string, n: number) => t(`guardrails.unit.${unit}`, { count: n, n: formatNumber(n) });

/** A guardrail's value in words, whether or not it is on: what it does for a switch, its limit or choice otherwise. */
export function valueText(t: TFunction, g: Guardrail, value: GuardrailState["value"]): string {
  if (g.kind === "number") return g.key === "tokens_per_day" && value === 0 ? t("guardrails.no_limit") : quantity(t, g.unit, value as number);
  if (g.kind === "choice") return t(`guardrails.option.${value as string}`);
  if (g.kind === "tables") {
    const n = (value as string[]).length;
    return n ? quantity(t, "tables", n) : t("guardrails.all_tables");
  }
  return t(`guardrails.effect.${g.key}`);
}

/** A state in a word or two, for the default, a level that differs and a change: "50%", "off". */
export function stateText(t: TFunction, g: Guardrail, s: GuardrailState): string {
  if (g.switchable && !s.active) return t("guardrails.default_off");
  return g.kind === "switch" ? t("guardrails.default_on") : valueText(t, g, s.value);
}

/** What an intervention stopped, as the server stored it (a value, a percentage, a count). */
export function interventionText(t: TFunction, key: string, detail: string | null): string {
  if (!detail) return "";
  if (key === "open_questions") return quantity(t, "questions", Number(detail));
  if (key === "tokens_per_day") return quantity(t, "tokens", Number(detail));
  if (key === "analyses_per_hour") return quantity(t, "analyses", Number(detail));
  return detail;
}

/** Who changed a guardrail, from what to what; for the tables, which were added and removed. */
export function changeText(t: TFunction, g: Guardrail, c: { by: string | null; before: GuardrailState; after: GuardrailState }): string {
  const by = c.by ?? "—";
  if (g.kind === "tables") {
    const [before, after] = [c.before.value as string[], c.after.value as string[]];
    const added = after.filter((x) => !before.includes(x));
    const removed = before.filter((x) => !after.includes(x));
    if (before.length && after.length && (added.length || removed.length)) {
      return `${by}: ${[added.length && t("guardrails.added", { names: added.join(", ") }),
        removed.length && t("guardrails.removed", { names: removed.join(", ") })].filter(Boolean).join("; ")}`;
    }
  }
  return t("guardrails.changed", { by, before: stateText(t, g, c.before), after: stateText(t, g, c.after) });
}
