import { useTranslation } from "react-i18next";
import type { Investigation } from "../../../api/types";

/** The language models that answered these runs (usually one): the provider's name and the model, under what
 *  they wrote. Nothing for runs from before the model was recorded. */
export function ModelLine({ runs }: { runs: Investigation[] }) {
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
    </div>
  );
}
