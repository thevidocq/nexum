import type { Investigation, VerdictCheck } from "../../../api/types";

export interface ModelName { provider: string; model: string }

/** The language models that answered these runs, each once. */
export function analysisModels(runs: Pick<Investigation, "provider_name" | "model">[]): ModelName[] {
  const seen = new Map<string, ModelName>();
  for (const r of runs) {
    if (r.model) seen.set(`${r.provider_name ?? ""}\u0000${r.model}`, { provider: r.provider_name ?? "", model: r.model });
  }
  return [...seen.values()];
}

/** The model that read the verdict to check it ("provider · model" in the check); null when it gave no report or was off. */
export function checkerModel(check?: Pick<VerdictCheck, "judge" | "checker">): ModelName | null {
  if (!check?.checker || check.judge !== "ok") return null;
  const at = check.checker.lastIndexOf(" · ");
  return at < 0 ? { provider: "", model: check.checker } : { provider: check.checker.slice(0, at), model: check.checker.slice(at + 3) };
}
