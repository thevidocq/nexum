import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { AiLevelView, AiProvider } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { PageHead } from "../../layouts/Shell";
import { Guardrails } from "../guardrails/Guardrails";
import { LevelEditor } from "./LevelEditor";
import { ProvidersPanel } from "./Providers";

/** Platform level of AI analysis (super admin): shared providers, defaults for every tenant, enforced rules. */
export function PlatformAi() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "guardrails" ? "guardrails" : "ai";
  return (
    <>
      <PageHead crumb={t("nav.platform")} title={t("ai.title")} />
      <div className="tabs" role="tablist">
        {(["ai", "guardrails"] as const).map((x) => (
          <button key={x} role="tab" type="button" aria-selected={tab === x}
            onClick={() => setParams(x === "ai" ? {} : { tab: x }, { replace: true })}>{t(`settings.tab_${x}`)}</button>
        ))}
      </div>
      {tab === "ai" ? <PlatformAiSettings /> : <Guardrails level="platform" endpoint="/api/v1/platform/guardrails" />}
    </>
  );
}

function PlatformAiSettings() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const view = useQuery({ queryKey: ["platform-ai"], queryFn: () => api.get<AiLevelView>("/api/v1/platform/ai") });
  const providers = useQuery({ queryKey: ["platform-ai-providers"], queryFn: () => api.get<AiProvider[]>("/api/v1/platform/ai/providers") });
  return (
    <>
      <p className="muted" style={{ margin: 0 }}>{t("ai.platform_intro")}</p>
      <ErrorAlert error={view.error ?? providers.error} />
      {view.data && providers.data && (
        <LevelEditor view={view.data} endpoint="/api/v1/platform/ai" prompts="/api/v1/platform/ai/prompts" providers={providers.data.filter((p) => p.shared)}
          models={<ProvidersPanel base="/api/v1/platform/ai/providers" own={providers.data} shared={[]} queryKey={["platform-ai-providers"]} />}
          onConflict={() => void view.refetch()} onSaved={(v) => qc.setQueryData(["platform-ai"], v)} />
      )}
    </>
  );
}
