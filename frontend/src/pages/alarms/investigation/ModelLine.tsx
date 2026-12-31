import { useTranslation } from "react-i18next";
import type { Investigation, VerdictCheck } from "../../../api/types";
import { promptName } from "../../ai/prompts/types";
import { analysisModels, checkerModel, type ModelName } from "./models";

/** Who did what, always in sight: the language model that wrote the analysis (usually one) and the one that checked
 *  the verdict, in two lines alike. Without a report of the checker model, it says that only the fixed rules checked.
 *  No line of the analysis for runs from before the model was recorded. */
export function ModelLine({ runs, check }: { runs: Investigation[]; check?: VerdictCheck }) {
  const { t } = useTranslation();
  const models = analysisModels(runs);
  const checker = checkerModel(check);
  if (!models.length && !check) return null;
  return (
    <div className="model-line">
      {models.length > 0 && <div><span>{t("investigation.model_analysis")}</span>{" "}
        {models.map((m, i) => <span key={i}>{i > 0 && "; "}<Name m={m} /></span>)}</div>}
      {check && <div><span>{t("investigation.model_check")}</span>{" "}
        {checker ? <Name m={checker} /> : t("investigation.model_check_rules")}</div>}
    </div>
  );
}

function Name({ m }: { m: ModelName }) {
  return <>{m.provider && <span className="model-name">{m.provider}</span>}<span className="mono">{m.provider ? " · " : ""}{m.model}</span></>;
}

/** The customized prompts these runs were given, with the version (of the guidance, only the category's). */
export function PromptLine({ runs }: { runs: Investigation[] }) {
  const { t } = useTranslation();
  const prompts = new Set(runs.flatMap((r) => (r.prompts?.custom ?? [])
    .filter((p) => !p.key.startsWith("guidance.") || p.key === `guidance.${r.result?.verdict?.initial_category ?? ""}`)
    .map((p) => `${promptName(t, p.key)} v${p.version}`)));
  if (!prompts.size) return null;
  return <div className="model-line">{t("investigation.prompt_line")} <span className="model-name">{[...prompts].join(", ")}</span></div>;
}
