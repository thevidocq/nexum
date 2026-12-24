import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { AiLevel, Guardrail, GuardrailsView } from "../../api/types";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { Spark } from "../../components/ListTrend";
import { formatDateTime, formatNumber } from "../../i18n";
import { GuardrailEditor } from "./GuardrailEditor";
import { RuleEditor } from "./RuleEditor";
import { RuleForm } from "./RuleForm";
import { actionsText, conditionsText } from "./rules";
import { stateText, valueText } from "./values";

const GROUPS: Guardrail["group"][] = ["verdict", "queries", "actions", "cases", "usage"];

/** The group of an organization's own rules. */
const RULES = "rules";

/** The guardrails of an organization (its rules, value, interventions, state) or the defaults of a tenant or of the platform (who
 *  differs instead of the interventions). A row opens in place; the group and the open row are in the URL. */
export function Guardrails({ level, endpoint }: { level: AiLevel; endpoint: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const queryKey = ["guardrails", endpoint];
  const q = useQuery({ queryKey, queryFn: () => api.get<GuardrailsView>(endpoint) });
  const ofOrganization = level === "organization";
  const group = [...(ofOrganization ? [RULES] : []), ...GROUPS].find((g) => g === params.get("group"));
  const [adding, setAdding] = useState(false);
  const open = params.get("open");
  const go = (name: "group" | "open", value: string | null) => setParams((p) => {
    const n = new URLSearchParams(p);
    if (value) n.set(name, value); else n.delete(name);
    if (name === "group") n.delete("open");
    return n;
  }, { replace: true });
  const items = q.data?.items ?? [];
  const rules = q.data?.rules ?? [];
  const saved = (v: GuardrailsView) => qc.setQueryData(queryKey, v);
  const others = level === "platform" ? "tenants" : "organizations";
  return (
    <>
      <p className="muted" style={{ margin: 0 }}>{t(`guardrails.intro_${level}`)}</p>
      <ErrorAlert error={q.error} />
      {q.data && (
        <>
          <Summary view={q.data} />
          <div className="g-bar">
            <div className="subtabs g-tabs" role="tablist" aria-label={t("guardrails.title")}>
              {[undefined, ...GROUPS, ...(ofOrganization ? [RULES] : [])].map((g) => (
                <button key={g ?? "all"} type="button" role="tab" aria-selected={group === g} onClick={() => go("group", g ?? null)}>
                  {t(g === RULES ? "guardrails.rule.tab" : g ? `guardrails.group.${g}` : "guardrails.all")}
                </button>
              ))}
            </div>
            {ofOrganization && !adding && (
              <button type="button" className="btn primary" onClick={() => setAdding(true)}>{t("guardrails.rule.new")}</button>
            )}
          </div>
          {adding && (
            <section className="panel" aria-label={t("guardrails.rule.new")}>
              <RuleForm endpoint={endpoint} onClose={() => setAdding(false)} onSaved={(v) => { saved(v); setAdding(false); }} />
            </section>
          )}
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
                {(!group || group === RULES) && rules.length > 0 && (
                  <>
                    {!group && <tr className="group-row"><td colSpan={5}>{t("guardrails.rule.group")}</td></tr>}
                    {rules.map((r) => (
                      <Row key={r.id} name={r.name} hint={conditionsText(t, r.conditions)} value={actionsText(t, r.actions)} active={r.enabled}
                        count={<Hits hits={r.hits} trend={r.trend} />} state={<State active={r.enabled} />} open={open === r.id}
                        onToggle={() => go("open", open === r.id ? null : r.id)}>
                        <RuleEditor key={r.version} rule={r} endpoint={endpoint} onClose={() => go("open", null)}
                          onSaved={saved} onDeleted={(v) => { saved(v); go("open", null); }} />
                      </Row>
                    ))}
                  </>
                )}
                {group === RULES && rules.length === 0 && <tr><td colSpan={5} className="muted">{t("guardrails.rule.none")}</td></tr>}
                {GROUPS.filter((g) => !group || g === group).map((g) => (
                  <Fragment key={g}>
                    {!group && <tr className="group-row"><td colSpan={5}>{t(`guardrails.group.${g}`)}</td></tr>}
                    {items.filter((i) => i.group === g).map((i) => (
                      <Row key={i.key} name={t(`guardrails.name.${i.key}`)} hint={t(`guardrails.hint.${i.key}`)} value={valueText(t, i, i.value)}
                        note={i.custom ? t("guardrails.default", { value: stateText(t, i, { active: i.default_active, value: i.default_value }) }) : undefined}
                        active={i.active} state={<State active={i.active} fixed={i.kind === "fixed"} />} open={open === i.key}
                        count={ofOrganization ? <Hits hits={i.hits} trend={i.trend} /> : i.kind === "fixed" ? <None /> : formatNumber(i.differing.length)}
                        onToggle={() => go("open", open === i.key ? null : i.key)}>
                        <GuardrailEditor item={i} level={level} version={q.data.version} endpoint={endpoint}
                          onClose={() => go("open", null)} onSaved={saved} />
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

function Row({ name, hint, value, note, active, count, state, open, onToggle, children }: {
  name: string; hint: string; value: string; note?: string; active: boolean; count: ReactNode; state: ReactNode;
  open: boolean; onToggle: () => void; children: ReactNode;
}) {
  return (
    <>
      <tr className={open ? "g-row open" : "g-row"} onClick={onToggle}>
        <td className="g-name">
          <button type="button" className="g-title" aria-expanded={open} onClick={(e) => { e.stopPropagation(); onToggle(); }}>{name}</button>
          <div className="g-sub">{hint}</div>
        </td>
        <td className={active ? "g-value" : "g-value inactive"}><div>{value}</div>{note && <div className="g-sub">{note}</div>}</td>
        <td className="g-hits">{count}</td>
        <td className="g-state">{state}</td>
        <td className="g-open"><Icon name="chevron" /></td>
      </tr>
      {open && <tr className="g-detail"><td colSpan={5}>{children}</td></tr>}
    </>
  );
}

const None = () => <span className="muted">—</span>;

function Hits({ hits, trend }: { hits: number | null; trend: number[] | null }) {
  return hits == null ? <None /> : <div className="g-trend"><span>{formatNumber(hits)}</span><Spark values={trend ?? []} /></div>;
}

function State({ active, fixed }: { active: boolean; fixed?: boolean }) {
  const { t } = useTranslation();
  if (fixed) return <span className="g-status fixed"><Icon name="lock" size={13} />{t("guardrails.fixed")}</span>;
  return <span className={active ? "g-status on" : "g-status"}><i aria-hidden="true" />{t(active ? "guardrails.on" : "guardrails.off")}</span>;
}

function Summary({ view }: { view: GuardrailsView }) {
  const { t } = useTranslation();
  const { items, rules, level, last_change: last } = view;
  const cells: [string, ReactNode, ReactNode?][] = [
    [t("guardrails.sum_active"), formatNumber(items.filter((i) => i.active).length + rules.filter((r) => r.enabled).length),
      t("guardrails.sum_of", { n: items.length + rules.length })],
    [t("guardrails.sum_custom"), formatNumber(items.filter((i) => i.custom).length)],
    level === "organization"
      ? [t("guardrails.sum_hits"), formatNumber([...items, ...rules].reduce((n, i) => n + (i.hits ?? 0), 0))]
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
