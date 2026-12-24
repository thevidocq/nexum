import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import type { AiLevel, Guardrail, GuardrailDetail, GuardrailState, GuardrailsView, GuardrailValue } from "../../api/types";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { formatDateTime, formatNumber } from "../../i18n";
import { IntInput } from "../ai/IntInput";
import { Toggle } from "../ai/SettingsLayout";
import { AlarmLine, List, Stale } from "./lists";
import { changeText, interventionText, stateText } from "./values";

/** What opens under a guardrail: its setting on the left; its last interventions, or who differs, and its changes on
 *  the right. */
export function GuardrailEditor({ item, level, version, endpoint, onClose, onSaved }: {
  item: Guardrail; level: AiLevel; version: number; endpoint: string; onClose: () => void; onSaved: (v: GuardrailsView) => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const qc = useQueryClient();
  // What the form started from. Changed meanwhile by someone else, it is not saved over without a look.
  const [base, setBase] = useState<GuardrailState & { version: number }>({ active: item.active, value: item.value, version });
  const [active, setActive] = useState(item.active);
  const [value, setValue] = useState<GuardrailValue>(item.value);
  const start = (s: GuardrailState, at: number) => { setBase({ active: s.active, value: s.value, version: at }); setActive(s.active); setValue(s.value); };
  const same = (a: GuardrailState, b: GuardrailState) => a.active === b.active && JSON.stringify(a.value) === JSON.stringify(b.value);
  // The value read again is another one: changed here, or at the level above it follows (then the version is the same).
  const moved = version >= base.version && !same(item, base);
  const untouched = same({ active, value }, base);
  const stale = moved && !untouched;
  useEffect(() => { if (moved && untouched) start(item, version); }, [moved, untouched]);  // eslint-disable-line react-hooks/exhaustive-deps
  const detailKey = ["guardrail", endpoint, item.key];
  const detail = useQuery({ queryKey: detailKey, queryFn: () => api.get<GuardrailDetail>(`${endpoint}/${item.key}`) });
  const sending = useRef(false);  // a double click sends once
  const save = useMutation({
    mutationFn: (body: { active?: boolean; value?: GuardrailValue; reset?: boolean }) =>
      api.patch<GuardrailsView>(`${endpoint}/${item.key}`, { version, ...body }),
    onSuccess: (v) => {
      const now = v.items.find((i) => i.key === item.key);
      if (now) start(now, v.version);
      onSaved(v);
      void qc.invalidateQueries({ queryKey: detailKey });
      toast.success(t("common.saved"));
    },
    onError: (e) => { if (e instanceof ApiError && e.code === "version_conflict") void qc.invalidateQueries({ queryKey: ["guardrails", endpoint] }); },
    onSettled: () => { sending.current = false; },
  });
  // The version is the level's: another setting changed, read again meanwhile. The same save can be sent.
  const conflict = save.error instanceof ApiError && save.error.code === "version_conflict";
  const next = item.kind === "tables" ? (value as string[]).map((x) => x.trim()).filter(Boolean) : value;
  const newValue = JSON.stringify(next) !== JSON.stringify(base.value) && (active || !item.switchable);
  const newActive = item.switchable && active !== base.active;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (sending.current) return;
    sending.current = true;
    save.mutate({ ...(newActive ? { active } : {}), ...(newValue ? { value: next } : {}) });
  };
  const byDefault = t("guardrails.default", { value: stateText(t, item, { active: item.default_active, value: item.default_value }) });
  return (
    <div className="g-editor">
      {item.kind === "fixed" ? <div><p className="g-note">{t("guardrails.fixed_hint")}</p></div> : (
        <form onSubmit={submit}>
          {item.switchable && (
            <div className="g-field"><span>{t("guardrails.col_state")}<small>{item.locked ? t("guardrails.locked") : item.kind === "switch" ? byDefault : null}</small></span>
              <Toggle label={t("common.enabled")} checked={active} disabled={item.locked} onChange={setActive} /></div>
          )}
          {item.kind !== "switch" && <Setting item={item} value={value} hint={byDefault} disabled={item.switchable && !active} onChange={setValue} />}
          {stale ? <Stale onReload={() => { save.reset(); start(item, version); }} /> : conflict ? (
            <div className="alert info" role="alert"><div>{t("guardrails.retry")}</div></div>) : <ErrorAlert error={save.error} />}
          <div className="g-actions">
            {item.custom && !item.locked && (
              <button type="button" className="link-btn" disabled={save.isPending || stale} onClick={() => save.mutate({ reset: true })}>{t("guardrails.restore")}</button>
            )}
            <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
            <button type="submit" className="btn primary" disabled={save.isPending || stale || !(newValue || newActive)}>{t("common.save")}</button>
          </div>
        </form>
      )}
      <div>
        <ErrorAlert error={detail.error} />
        {level === "organization" ? item.hits != null && (
          <List title={t("guardrails.recent")} empty={detail.data ? t("guardrails.no_recent") : ""}>
            {detail.data?.recent.map((r, i) => (
              <AlarmLine key={i} alarm={r} detail={interventionText(t, item.key, r.detail)} />
            ))}
          </List>
        ) : item.kind !== "fixed" && (
          <List title={t("guardrails.differing")} empty={t("guardrails.no_differing")}>
            {item.differing.map((d) => (
              <div key={d.id} className="g-line two">
                {level === "tenant" ? <Link to={`/organizations/${d.id}?tab=guardrails&open=${item.key}`}>{d.name}</Link> : <span>{d.name}</span>}
                <span className="g-meta">{stateText(t, item, d)}</span></div>
            ))}
          </List>
        )}
        {item.kind !== "fixed" && (
          <List title={t("guardrails.changes")} empty={detail.data ? t("guardrails.no_changes") : ""}>
            {detail.data?.changes.map((c, i) => (
              <div key={i} className="g-line two">
                <span>{changeText(t, item, c)}</span>
                <span className="g-meta">{formatDateTime(c.at)}</span></div>
            ))}
          </List>
        )}
      </div>
    </div>
  );
}

function Setting({ item, value, hint, disabled, onChange }: {
  item: Guardrail; value: GuardrailValue; hint: string; disabled: boolean; onChange: (v: GuardrailValue) => void;
}) {
  const { t } = useTranslation();
  if (item.kind === "number") {
    return (
      <label className="g-field"><span>{t("guardrails.setting")}
        <small>{hint} · {t("guardrails.range", { low: formatNumber(item.low), high: formatNumber(item.high) })}{item.key === "tokens_per_day" && item.low === 0 && ` · ${t("guardrails.zero")}`}</small></span>
        <span className="g-number"><IntInput min={item.low} max={item.high} disabled={disabled} value={value as number} onChange={onChange} />
          {t(`guardrails.suffix.${item.unit}`, { count: value as number })}</span></label>
    );
  }
  if (item.kind === "choice") {
    return (
      <label className="g-field stack"><span>{t("guardrails.setting")}<small>{hint}</small></span>
        <select className="input" value={value as string} onChange={(e) => onChange(e.target.value)}>
          {item.options.map((o) => <option key={o} value={o}>{t(`guardrails.option.${o}`)}</option>)}
        </select></label>
    );
  }
  return (
    <label className="g-field stack"><span>{t("guardrails.name.allowed_tables")}<small>{t("guardrails.tables_hint")}</small></span>
      <textarea className="input mono" rows={5} value={(value as string[]).join("\n")} onChange={(e) => onChange(e.target.value.split("\n"))} /></label>
  );
}
