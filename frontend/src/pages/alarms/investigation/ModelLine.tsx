import { useTranslation } from "react-i18next";
import type { Investigation } from "../../../api/types";
import { promptName } from "../../ai/prompts/types";

/** The language models that answered these runs (usually one): the provider's name and the model, under what
 *  they wrote, and the customized prompts they were given, with the version (of the guidance, only the category's).
 *  Nothing for runs from before the model was recorded. The verdict shows the model under its date, and the prompts
 *  (`PromptLine`) in its details. */
export function ModelLine({ runs, prompts = true }: { runs: Investigation[]; prompts?: boolean }) {
  const { t } = useTranslation();
  const seen = new Map<string, { provider: string; model: string }>();
  for (const r of runs) {
    if (r.model) seen.set(`${r.provider_name ?? ""}\u0000${r.model}`, { provider: r.provider_name ?? "", model: r.model });
  }
  if (!seen.size) return null;
  return (
    <div className="model-line">{t("investigation.model_line")}{" "}
      {[...seen.values()].map((m, i) => (
        <span key={i}>{i > 0 && "; "}{m.provider && <span className="model-name">{m.provider}</span>}
          <span className="mono">{m.provider ? " · " : ""}{m.model}</span></span>
      ))}
      {prompts && <PromptLine runs={runs} />}
    </div>
  );
}

/** The customized prompts these runs were given. */
export function PromptLine({ runs }: { runs: Investigation[] }) {
  const { t } = useTranslation();
  const prompts = new Set(runs.flatMap((r) => (r.prompts?.custom ?? [])
    .filter((p) => !p.key.startsWith("guidance.") || p.key === `guidance.${r.result?.verdict?.initial_category ?? ""}`)
    .map((p) => `${promptName(t, p.key)} v${p.version}`)));
  if (!prompts.size) return null;
  return <div className="prompt-line">{t("investigation.prompt_line")} <span className="model-name">{[...prompts].join(", ")}</span></div>;
}
