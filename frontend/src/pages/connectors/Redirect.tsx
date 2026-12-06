import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Navigate, useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { Connector } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";

/** Earlier links (/connectors/:id) open the source inside its organization. */
export function ConnectorRedirect() {
  const { id = "" } = useParams();
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["connector", id], queryFn: () => api.get<Connector>(`/api/v1/connectors/${id}`) });
  if (q.error) return <ErrorAlert error={q.error} />;
  if (!q.data) return <div className="muted">{t("common.loading")}</div>;
  return <Navigate to={`/organizations/${q.data.organization.id}/sources/${q.data.id}`} replace />;
}
