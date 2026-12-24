import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AiLevelView } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { LevelEditor } from "./LevelEditor";
import { ProvidersPanel, useTenantProviders } from "./Providers";

/** Tenant level of AI analysis (Settings › AI analysis): the tenant's models and its defaults. */
export function TenantAi() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const view = useQuery({ queryKey: ["tenant-ai"], queryFn: () => api.get<AiLevelView>("/api/v1/ai/settings") });
  const providers = useTenantProviders();
  const all = [...(providers.data?.own ?? []), ...(providers.data?.shared ?? [])];
  return (
    <>
      <p className="muted" style={{ margin: 0 }}>{t("ai.tenant_intro")}</p>
      <ErrorAlert error={view.error ?? providers.error} />
      {view.data && providers.data && (
        <LevelEditor view={view.data} endpoint="/api/v1/ai/settings" providers={all} testMentis="/api/v1/ai/mentis/test" prompts="/api/v1/ai/prompts"
          models={<ProvidersPanel base="/api/v1/ai/providers" own={providers.data.own} shared={providers.data.shared} queryKey={["ai-providers"]} />}
          onConflict={() => void view.refetch()} onSaved={(v) => { qc.setQueryData(["tenant-ai"], v); void qc.invalidateQueries({ queryKey: ["mentis-customers"] }); }} />
      )}
    </>
  );
}
