import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AiLevelView, AiProvider } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { PageHead } from "../../layouts/Shell";
import { LevelEditor } from "./LevelEditor";
import { ProvidersPanel } from "./Providers";

/** Platform level of AI analysis (super admin): shared providers, defaults for every tenant, enforced rules. */
export function PlatformAi() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const view = useQuery({ queryKey: ["platform-ai"], queryFn: () => api.get<AiLevelView>("/api/v1/platform/ai") });
  const providers = useQuery({ queryKey: ["platform-ai-providers"], queryFn: () => api.get<AiProvider[]>("/api/v1/platform/ai/providers") });
  return (
    <>
      <PageHead crumb={t("nav.platform")} title={t("ai.title")} />
      <p className="muted" style={{ margin: "-6px 0 0" }}>{t("ai.platform_intro")}</p>
      <ErrorAlert error={view.error ?? providers.error} />
      {providers.data && <ProvidersPanel base="/api/v1/platform/ai/providers" own={providers.data} shared={[]} queryKey={["platform-ai-providers"]} />}
      {view.data && providers.data && (
        <LevelEditor view={view.data} endpoint="/api/v1/platform/ai" providers={providers.data.filter((p) => p.shared)}
          testMentis="/api/v1/platform/ai/mentis/test" onSaved={(v) => qc.setQueryData(["platform-ai"], v)} />
      )}
    </>
  );
}
