import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import type { Connector, Organization } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { PageHead } from "../../layouts/Shell";
import { health } from "../connectors/health";
import { OrganizationForm } from "./Form";

export function Organizations() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["organizations"], queryFn: () => api.get<Organization[]>("/api/v1/organizations") });
  const sources = useQuery({ queryKey: ["connectors"], queryFn: () => api.get<Connector[]>("/api/v1/connectors"),
    enabled: can("connector.read"), refetchInterval: 30_000 });
  const [creating, setCreating] = useState(false);
  const of = (id: string) => (sources.data ?? []).filter((c) => c.organization.id === id);

  return (
    <>
      <PageHead crumb={t("nav.administration")} title={t("organizations.title")}>
        {can("organization.manage") && (
          <button className="btn primary" type="button" onClick={() => setCreating(true)}>
            <Icon name="plus" /> {t("organizations.new")}
          </button>
        )}
      </PageHead>
      <section className="panel">
        <ErrorAlert error={q.error} />
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>{t("organizations.name")}</th>
                <th>{t("organizations.code")}</th>
                {can("connector.read") && <th>{t("organizations.sources")}</th>}
                <th>{t("common.status")}</th>
              </tr>
            </thead>
            <tbody>
              {q.data?.map((o) => {
                const list = of(o.id);
                const failing = list.filter((c) => health(c) === "failing").length;
                const degraded = list.filter((c) => health(c) === "degraded").length;
                return (
                  <tr key={o.id} className="clickable" onClick={() => navigate(`/organizations/${o.id}`)}>
                    <td style={{ fontWeight: 500 }}><Link to={`/organizations/${o.id}`} onClick={(e) => e.stopPropagation()}>{o.name}</Link></td>
                    <td className="mono">{o.code}</td>
                    {can("connector.read") && (
                      <td>
                        <span className="mono">{list.length}</span>
                        {failing > 0 && <span className="tag danger"> · {t("health.failing")} {failing}</span>}
                        {degraded > 0 && <span className="tag warn"> · {t("health.degraded")} {degraded}</span>}
                      </td>
                    )}
                    <td><span className={`tag ${o.active ? "" : "warn"}`}>{o.active ? t("common.active_f") : t("common.inactive_f")}</span></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {q.data?.length === 0 && <div className="empty">{t("organizations.empty")}</div>}
        </div>
      </section>
      {creating && <OrganizationForm organization={null} onClose={() => setCreating(false)} />}
    </>
  );
}
