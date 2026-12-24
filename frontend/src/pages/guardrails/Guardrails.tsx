import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useEffect, useRef, type ReactNode } from "react";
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

/** The guardrails of an organization (its rules, value, interventions, state) or the defaults of a tenant or of the platform (who
 *  differs instead of the interventions). A row opens in place; the open row is in the URL. */
/** `adding`: the form of a new rule is open (its button is in the page's header). */
export function Guardrails({ level, endpoint, adding = false, onAdded }: {
  level: AiLevel; endpoint: string; adding?: boolean; onAdded?: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const queryKey = ["guardrails", endpoint];
  const q = useQuery({ queryKey, queryFn: () => api.get<GuardrailsView>(endpoint) });
  const ofOrganization = level === "organization";
  const open = params.get("open");
  const show = (key: string | null) => setParams((p) => {
    const n = new URLSearchParams(p);
    if (key) n.set("open", key); else n.delete("open");
    return n;
  }, { replace: true });
  // A link to a guardrail shows it, wherever it is in the list.
  const shown = useRef(false);
  useEffect(() => {
    if (!q.data || shown.current) return;
    shown.current = true;
    if (open) document.querySelector(".g-row.open")?.scrollIntoView({ block: "center" });
  }, [q.data, open]);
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
          {adding && (
            <section className="panel" aria-label={t("guardrails.rule.new")}>
              <RuleForm endpoint={endpoint} onClose={() => onAdded?.()} onSaved={(v) => { saved(v); onAdded?.(); }} />
            </section>
          )}
          <section className="panel guardrails">
            <div className="table-wrap"><table className="tbl">
              <thead><tr>
                <th>{t("guardrails.col_name")}</th>
                <th className="g-value">{t("guardrails.col_value")}</th>
                <th className="g-hits">{t(ofOrganization ? "guardrails.col_hits" : `guardrails.col_${others}`)}</th>
                <th className="g-state">{t("guardrails.col_state")}</th>
                <th className="g-open"><span className="sr-only">{t("guardrails.col_open")}</span></th>
              </tr></thead>
              <tbody>
                {rules.length > 0 && (
                  <>
                    <tr className="group-row"><td colSpan={5}>{t("guardrails.rule.group")}</td></tr>
                    {rules.map((r) => (
                      <Row key={r.id} name={r.name} hint={conditionsText(t, r.conditions)} value={actionsText(t, r.actions)} active={r.enabled}
                        count={<Hits hits={r.hits} trend={r.trend} />} state={<State active={r.enabled} />} open={open === r.id}
                        onToggle={() => show(open === r.id ? null : r.id)}>
                        <RuleEditor rule={r} endpoint={endpoint} onClose={() => show(null)}
                          onSaved={saved} onDeleted={(v) => { saved(v); show(null); }} />
                      </Row>
                    ))}
                  </>
                )}
                {GROUPS.map((g) => (
                  <Fragment key={g}>
                    <tr className="group-row"><td colSpan={5}>{t(`guardrails.group.${g}`)}</td></tr>
                    {items.filter((i) => i.group === g).map((i) => (
                      <Row key={i.key} name={t(`guardrails.name.${i.key}`)} hint={t(`guardrails.hint.${i.key}`)} value={valueText(t, i, i.value)}
                        note={i.custom ? t("guardrails.default", { value: stateText(t, i, { active: i.default_active, value: i.default_value }) }) : undefined}
                        active={i.active} state={<State active={i.active} fixed={i.kind === "fixed"} />} open={open === i.key}
                        count={ofOrganization ? <Hits hits={i.hits} trend={i.trend} /> : i.kind === "fixed" ? <None /> : formatNumber(i.differing.length)}
                        onToggle={() => show(open === i.key ? null : i.key)}>
                        <GuardrailEditor item={i} level={level} version={q.data.version} endpoint={endpoint}
                          onClose={() => show(null)} onSaved={saved} />
                      </Row>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table></div>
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
  if (fixed) return <span className="sev muted g-fixed"><Icon name="lock" size={13} />{t("guardrails.fixed")}</span>;
  return <span className={active ? "sev" : "sev muted"}><span className={active ? "dot healthy" : "dot g-off"} aria-hidden="true" />{t(active ? "guardrails.on" : "guardrails.off")}</span>;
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
    <section className="trend g-summary">
      {cells.map(([label, value, more], i) => (
        <div key={label} className="trend-cell"><div className="trend-label">{label}</div>
          <div className={i === 3 ? "trend-value g-when" : "trend-value"}>{value}{i === 0 && <span> {more}</span>}</div>
          {i === 3 && more && <div className="trend-sub">{more}</div>}</div>
      ))}
    </section>
  );
}
