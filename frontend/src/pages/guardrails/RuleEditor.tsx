import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "../../api/client";
import type { GuardrailRule, GuardrailsView, RuleDetail } from "../../api/types";
import { ConfirmButton } from "../../components/ConfirmButton";
import { ErrorAlert } from "../../components/Feedback";
import { formatDateTime } from "../../i18n";
import { AlarmLine, List, Stale } from "./lists";
import { RELOAD, RuleForm } from "./RuleForm";

/** What opens under a rule: the form to change it, its last interventions and its changes. */
export function RuleEditor({ rule, endpoint, onClose, onSaved, onDeleted }: {
  rule: GuardrailRule; endpoint: string; onClose: () => void; onSaved: (v: GuardrailsView) => void; onDeleted: (v: GuardrailsView) => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  // The version the form started from: changed meanwhile by someone else, the form keeps what is written and says so.
  const [base, setBase] = useState(rule);
  const stale = rule.version > base.version;
  const url = `${endpoint.replace(/\/guardrails$/, "/guardrail-rules")}/${rule.id}`;
  const detail = useQuery({ queryKey: ["guardrail-rule", rule.id, rule.version], queryFn: () => api.get<RuleDetail>(url) });
  const remove = useMutation({ mutationFn: () => api.del<GuardrailsView>(`${url}?version=${rule.version}`), onSuccess: onDeleted,
    onError: (e) => { if (e instanceof ApiError && RELOAD.has(e.code)) void qc.invalidateQueries({ queryKey: ["guardrails", endpoint] }); } });
  return (
    <>
      <RuleForm key={base.version} rule={base} endpoint={endpoint} onClose={onClose}
        onSaved={(v) => { const now = v.rules.find((x) => x.id === rule.id); if (now) setBase(now); onSaved(v); }}
        stale={stale && <Stale onReload={() => setBase(rule)} />}
        more={<ConfirmButton className="btn danger" label={t("common.delete")} disabled={remove.isPending} onConfirm={() => remove.mutate()} />} />
      <ErrorAlert error={(stale ? null : remove.error) ?? detail.error} />
      <div className="g-rule-history">
        <List title={t("guardrails.recent")} empty={detail.data ? t("guardrails.no_recent") : ""}>
          {detail.data?.recent.map((r, i) => <AlarmLine key={i} alarm={r} detail={r.detail ? t(`guardrails.rule.done.${r.detail}`) : ""} />)}
        </List>
        <List title={t("guardrails.changes")} empty="">
          {detail.data?.changes.map((c, i) => (
            <div key={i} className="g-line two"><span>{t(`guardrails.rule.change.${c.action}`, { by: c.by ?? "—" })}</span>
              <span className="g-meta">{formatDateTime(c.at)}</span></div>
          ))}
        </List>
      </div>
    </>
  );
}
