import { useTranslation } from "react-i18next";
import type { Investigation } from "../../../api/types";
import { objective } from "../investigation/StepTable";
import type { Exchange, Party } from "./trace";

/** The names of the parties and of the exchanges, in the user's language. */
export function useNames(run: Investigation, source: string) {
  const { t } = useTranslation();
  const party: Record<Party, string> = { nexum: "Nexum", alarm: t("analysis.party_alarm"), model: t("analysis.party_agent"), check: t("analysis.party_check"),
    source, integration: t("analysis.party_integration"), related: t("analysis.party_related"), knowledge: "Mentis" };
  const step = (e: Exchange) => run.steps.find((s) => s.seq === e.seq);
  /** What an exchange is about, in one line. */
  const title = (e: Exchange): string => {
    const s = step(e);
    if (e.party === "nexum") return t("analysis.prepares");
    if (e.party === "alarm") return t("analysis.classifies");
    if (e.party === "check") return t("analysis.checks");
    if (e.party === "model") return e.purpose === "verdict" ? t("analysis.writes_verdict") : t("analysis.thinks");
    if (e.party === "knowledge" && s?.kind !== "context") return t("analysis.asks_classification");
    return (s && objective(s, t)) || e.detail || t("analysis.waiting");
  };
  return { party, step, title };
}
