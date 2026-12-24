import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { AiLevel, Guardrail, GuardrailsView } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { Spark } from "../../components/ListTrend";
import { formatDateTime, formatNumber } from "../../i18n";
import { GuardrailEditor } from "./GuardrailEditor";
import { stateText, valueText } from "./values";

const GROUPS: Guardrail["group"][] = ["verdict", "queries", "actions", "cases", "usage"];

/** The guardrails of an organization (value, interventions, state) or the defaults of a tenant or of the platform (who
 *  differs instead of the interventions). A row opens in place; the group and the open row are in the URL. */
export function Guardrails({ level, endpoint }: { level: AiLevel; endpoint: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const queryKey = ["guardrails", endpoint];
  const q = useQuery({ queryKey, queryFn: () => api.get<GuardrailsView>(endpoint) });
  const group = GROUPS.find((g) => g === params.get("group"));
  const open = params.get("open");
  const go = (name: "group" | "open", value: string | null) => setParams((p) => {
    const n = new URLSearchParams(p);
    if (value) n.set(name, value); else n.delete(name);
    if (name === "group") n.delete("open");
    return n;
  }, { replace: true });
  const items = q.data?.items ?? [];
  const ofOrganization = level === "organization";
  const others = level === "platform" ? "tenants" : "organizations";
  return (
    <>
      <p className="muted" style={{ margin: 0 }}>{t(`guardrails.intro_${level}`)}</p>
      <ErrorAlert error={q.error} />
      {q.data && (
        <>
          <Summary view={q.data} />
          <div className="subtabs g-tabs" role="tablist" aria-label={t("guardrails.title")}>
            {[undefined, ...GROUPS].map((g) => (
              <button key={g ?? "all"} type="button" role="tab" aria-selected={group === g} onClick={() => go("group", g ?? null)}>
                {t(g ? `guardrails.group.${g}` : "guardrails.all")}
              </button>
            ))}
          </div>
          <section className="panel guardrails">
            <table className="tbl">
              <thead><tr>
                <th>{t("guardrails.col_name")}</th>
                <th className="g-value">{t("guardrails.col_value")}</th>
                <th className="g-hits">{t(ofOrganization ? "guardrails.col_hits" : `guardrails.col_${others}`)}</th>
                <th className="g-state">{t("guardrails.col_state")}</th>
                <th className="g-open"><span className="sr-only">{t("guardrails.col_open")}</span></th>
              </tr></thead>
              <tbody>
                {GROUPS.filter((g) => !group || g === group).map((g) => (
                  <Fragment key={g}>
                    {!group && <tr className="group-row"><td colSpan={5}>{t(`guardrails.group.${g}`)}</td></tr>}
                    {items.filter((i) => i.group === g).map((i) => (
                      <Row key={i.key} item={i} ofOrganization={ofOrganization} open={open === i.key}
                        onToggle={() => go("open", open === i.key ? null : i.key)}>
                        <GuardrailEditor item={i} level={level} version={q.data.version} endpoint={endpoint}
                          onClose={() => go("open", null)} onSaved={(v) => qc.setQueryData(queryKey, v)} />
                      </Row>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}
    </>
  );
}

function Row({ item, ofOrganization, open, onToggle, children }: {
  item: Guardrail; ofOrganization: boolean; open: boolean; onToggle: () => void; children: ReactNode;
}) {
  const { t } = useTranslation();
  const name = t(`guardrails.name.${item.key}`);
  return (
    <>
      <tr className={open ? "g-row open" : "g-row"} onClick={onToggle}>
        <td className="g-name">
          <button type="button" className="g-title" aria-expanded={open} onClick={(e) => { e.stopPropagation(); onToggle(); }}>{name}</button>
          <div className="g-sub">{t(`guardrails.hint.${item.key}`)}</div>
        </td>
        <td className={item.active ? "g-value" : "g-value inactive"}>
          <div>{valueText(t, item, item.value)}</div>
          {item.custom && <div className="g-sub">{t("guardrails.default", { value: stateText(t, item, { active: item.default_active, value: item.default_value }) })}</div>}
        </td>
        <td className="g-hits">
          {ofOrganization ? (item.hits == null ? <span className="muted">—</span>
            : <div className="g-trend"><span>{formatNumber(item.hits)}</span><Spark values={item.trend ?? []} /></div>)
            : item.kind === "fixed" ? <span className="muted">—</span> : formatNumber(item.differing.length)}
        </td>
        <td className="g-state"><State item={item} /></td>
        <td className="g-open"><Icon name="chevron" /></td>
      </tr>
      {open && <tr className="g-detail"><td colSpan={5}>{children}</td></tr>}
    </>
  );
}

function State({ item }: { item: Guardrail }) {
  const { t } = useTranslation();
  if (item.kind === "fixed") return <span className="g-status fixed"><Icon name="lock" size={13} />{t("guardrails.fixed")}</span>;
  return <span className={item.active ? "g-status on" : "g-status"}><i aria-hidden="true" />{t(item.active ? "guardrails.on" : "guardrails.off")}</span>;
}

function Summary({ view }: { view: GuardrailsView }) {
  const { t } = useTranslation();
  const { items, level, last_change: last } = view;
  const cells: [string, ReactNode, ReactNode?][] = [
    [t("guardrails.sum_active"), formatNumber(items.filter((i) => i.active).length), t("guardrails.sum_of", { n: items.length })],
    [t("guardrails.sum_custom"), formatNumber(items.filter((i) => i.custom).length)],
    level === "organization"
      ? [t("guardrails.sum_hits"), formatNumber(items.reduce((n, i) => n + (i.hits ?? 0), 0))]
      : [t(level === "tenant" ? "guardrails.sum_organizations" : "guardrails.sum_tenants"),
        formatNumber(new Set(items.flatMap((i) => i.differing.map((d) => d.id))).size)],
    last ? [t("guardrails.sum_last"), formatDateTime(last.at), last.by] : [t("guardrails.sum_last"), t("guardrails.never")],
  ];
  return (
    <section className="g-summary">
      {cells.map(([label, value, more]) => (
        <div key={label}><div className="g-sub">{label}</div><div className="g-figure">{value}{more && <span> {more}</span>}</div></div>
      ))}
    </section>
  );
}
