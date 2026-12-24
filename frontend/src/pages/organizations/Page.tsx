import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { Connector, Organization } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { SourcesTable, sourceCounts } from "../../components/SourcesTable";
import { formatDateTime } from "../../i18n";
import { PageHead } from "../../layouts/Shell";
import { OrganizationAi } from "../ai/OrganizationAi";
import { Guardrails } from "../guardrails/Guardrails";
import { OrganizationIntegrations } from "../integrations/OrganizationIntegrations";
import { OrganizationForm } from "./Form";

type Tab = "overview" | "sources" | "integrations" | "ai" | "guardrails";

/** One organization: overview, its sources, its AI analysis settings and its guardrails. */
export function OrganizationPage() {
  const { id = "" } = useParams();
  const { t } = useTranslation();
  const { can } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState(false);
  const org = useQuery({ queryKey: ["organization", id], queryFn: () => api.get<Organization>(`/api/v1/organizations/${id}`) });
  const all = useQuery({ queryKey: ["connectors"], queryFn: () => api.get<Connector[]>("/api/v1/connectors"),
    enabled: can("connector.read"), refetchInterval: 30_000 });
  const sources = (all.data ?? []).filter((c) => c.organization.id === id);
  const o = org.data;
  const tabs: Tab[] = ["overview", ...(can("connector.read") ? ["sources" as Tab, "integrations" as Tab] : []),
    ...(can("settings.manage") ? ["ai" as Tab, "guardrails" as Tab] : [])];
  const tab = tabs.find((x) => x === params.get("tab")) ?? "overview";  // one the user may open
  const [addingIntegration, setAddingIntegration] = useState(false);
  const [addingRule, setAddingRule] = useState(false);

  return (
    <>
      <PageHead crumb={<Link to="/organizations">{t("organizations.title")}</Link>} title={o?.name ?? "…"}>
        {o && tab === "overview" && can("organization.manage") && (
          <button className="btn" type="button" onClick={() => setEditing(true)}>{t("common.edit")}</button>
        )}
        {o && tab === "integrations" && can("connector.manage") && (
          <button className="btn primary" type="button" onClick={() => setAddingIntegration(true)}><Icon name="plus" /> {t("integrations.add")}</button>
        )}
        {o && tab === "guardrails" && can("settings.manage") && !addingRule && (
          <button className="btn primary" type="button" onClick={() => setAddingRule(true)}><Icon name="plus" /> {t("guardrails.rule.new")}</button>
        )}
        {o && tab === "sources" && can("connector.manage") && (
          <Link className="btn primary" to={`/organizations/${id}/sources/new`}><Icon name="plus" /> {t("sources.add")}</Link>
        )}
      </PageHead>
      {o && (
        <div className="meta-line" style={{ marginTop: -6 }}>
          <span className="mono">{o.code}</span>
          <span>{o.active ? t("common.active_f") : t("common.inactive_f")}</span>
        </div>
      )}
      <ErrorAlert error={org.error} />
      {o && (
        <div className="tabs" role="tablist">
          {tabs.map((x) => (
            <button key={x} role="tab" type="button" aria-selected={tab === x} onClick={() => { setAddingRule(false); setParams(x === "overview" ? {} : { tab: x }, { replace: true }); }}>
              {t(`organizations.tab_${x}`)}
              {x === "sources" && <span className="count">{sources.length}</span>}
            </button>
          ))}
        </div>
      )}
      {o && tab === "overview" && <Overview org={o} sources={can("connector.read") ? sources : null} onSources={() => setParams({ tab: "sources" })} />}
      {o && tab === "sources" && (
        <section className="panel">
          <ErrorAlert error={all.error} />
          <SourcesTable sources={sources} onOpen={(c) => navigate(`/organizations/${id}/sources/${c.id}`)} />
        </section>
      )}
      {o && tab === "integrations" && (
        <OrganizationIntegrations orgId={o.id} canManage={can("connector.manage")} adding={addingIntegration}
          onAdded={() => setAddingIntegration(false)} />
      )}
      {o && tab === "ai" && <OrganizationAi organization={o} />}
      {o && tab === "guardrails" && <Guardrails level="organization" endpoint={`/api/v1/organizations/${o.id}/guardrails`}
        adding={addingRule} onAdded={() => setAddingRule(false)} />}
      {editing && o && <OrganizationForm organization={o} onClose={() => setEditing(false)} />}
    </>
  );
}

function Overview({ org, sources, onSources }: { org: Organization; sources: Connector[] | null; onSources: () => void }) {
  const { t } = useTranslation();
  const n = sources ? sourceCounts(sources) : null;
  return (
    <div className="split">
      <section className="panel primary">
        <div className="panel-head">{t("organizations.details")}</div>
        <div className="panel-body">
          <dl className="props">
            <dt>{t("organizations.name")}</dt><dd>{org.name}</dd>
            <dt>{t("organizations.code")}</dt><dd className="mono">{org.code}</dd>
            <dt>{t("organizations.description")}</dt><dd style={{ whiteSpace: "pre-wrap" }}>{org.description || "—"}</dd>
            <dt>{t("common.status")}</dt><dd>{org.active ? t("common.active_f") : t("common.inactive_f")}</dd>
            <dt>{t("organizations.created")}</dt><dd className="mono">{formatDateTime(org.created_at)}</dd>
          </dl>
        </div>
      </section>
      {n && (
        <section className="panel aside">
          <div className="panel-head">{t("organizations.tab_sources")}</div>
          <div className="panel-body">
            <dl className="props">
              <dt>{t("sources.total")}</dt><dd className="mono">{n.total}</dd>
              <dt>{t("sources.n_healthy")}</dt><dd className="mono">{n.healthy}</dd>
              <dt>{t("sources.n_degraded")}</dt><dd className="mono" style={{ color: n.degraded ? "var(--warn)" : undefined }}>{n.degraded}</dd>
              <dt>{t("sources.n_failing")}</dt><dd className="mono" style={{ color: n.failing ? "var(--danger-text)" : undefined }}>{n.failing}</dd>
              <dt>{t("sources.alarms_24h")}</dt><dd className="mono">{n.alarms}</dd>
            </dl>
            <button type="button" className="cell-link" style={{ marginTop: 14, color: "var(--accent-text)" }} onClick={onSources}>
              {t("organizations.open_sources")}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}
