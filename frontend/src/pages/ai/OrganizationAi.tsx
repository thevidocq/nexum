import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AiLevelView, Organization } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { LevelEditor } from "./LevelEditor";

/** Organization level of AI analysis: what differs from the tenant for this organization. */
export function OrganizationAi({ organization }: { organization: Organization }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const key = ["organization-ai", organization.id];
  const view = useQuery({ queryKey: key, queryFn: () => api.get<AiLevelView>(`/api/v1/organizations/${organization.id}/ai`) });
  return (
    <>
      <p className="muted" style={{ margin: 0 }}>{t("ai.organization_intro")}</p>
      <ErrorAlert error={view.error} />
      {view.data && (
        <LevelEditor view={view.data} endpoint={`/api/v1/organizations/${organization.id}/ai`} providers={view.data.providers ?? []}
          onConflict={() => void view.refetch()} onSaved={(v) => qc.setQueryData(key, v)} />
      )}
    </>
  );
}
