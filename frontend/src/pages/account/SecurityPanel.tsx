import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { passwordProblems } from "../TokenPassword";
import { SetRow } from "./SetRow";

const RULES = ["password.rule_length", "password.rule_case", "password.rule_digit"];
const EMPTY = { current: "", next: "", repeat: "" };

/** Second factor (read only) and the password: a button that opens a short form in the row. */
export function SecurityPanel() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [pw, setPw] = useState(EMPTY);
  const change = useMutation({
    mutationFn: () => api.post("/api/v1/account/password", { current_password: pw.current, new_password: pw.next }),
    onSuccess: () => {
      setPw(EMPTY); setOpen(false);
      void qc.invalidateQueries({ queryKey: ["sessions"] });
      toast.success(t("account.password_changed"));
    },
  });
  if (!me) return null;
  const problems = passwordProblems(pw.next);
  const mismatch = pw.repeat.length > 0 && pw.next !== pw.repeat;
  const invalid = !pw.current || problems.length > 0 || pw.next !== pw.repeat;
  const close = () => { setPw(EMPTY); setOpen(false); change.reset(); };

  return (
    <section className="panel">
      <div className="panel-head">{t("account.security")}</div>
      <div className="set-rows">
        <SetRow label={t("users.mfa")} desc={t("account.mfa_desc")}>
          <span className="set-fixed">{me.mfa_enabled ? t("users.mfa_on") : t("users.mfa_exempt")}</span>
        </SetRow>
        <SetRow label={t("account.password")} desc={t("account.password_hint")} top={open}>
          {!open ? (
            <div><button className="btn" type="button" onClick={() => setOpen(true)}>{t("account.change_password")}</button></div>
          ) : (
            <form className="pw-form" onSubmit={(e: FormEvent) => { e.preventDefault(); if (!invalid) change.mutate(); }}>
              <ErrorAlert error={change.error} />
              <label className="field"><span>{t("account.current_password")}</span>
                <input className="input" type="password" autoComplete="current-password" autoFocus value={pw.current}
                  onChange={(e) => setPw({ ...pw, current: e.target.value })} /></label>
              <label className="field"><span>{t("password.new")}</span>
                <input className="input" type="password" autoComplete="new-password" value={pw.next}
                  onChange={(e) => setPw({ ...pw, next: e.target.value })} /></label>
              <ul className="pw-rules" aria-live="polite">
                {RULES.map((r) => {
                  const ok = pw.next.length > 0 && !problems.includes(r);
                  return <li key={r} className={ok ? "ok" : ""}><Icon name="check" size={13} />{t(r)}</li>;
                })}
              </ul>
              <label className="field"><span>{t("password.repeat")}</span>
                <input className="input" type="password" autoComplete="new-password" value={pw.repeat} aria-invalid={mismatch}
                  onChange={(e) => setPw({ ...pw, repeat: e.target.value })} />
                {mismatch && <span className="hint error">{t("password.mismatch")}</span>}</label>
              <div className="pw-actions">
                <button className="btn" type="button" onClick={close}>{t("common.cancel")}</button>
                <button className="btn primary" type="submit" disabled={invalid || change.isPending}>{t("account.change_password")}</button>
              </div>
            </form>
          )}
        </SetRow>
      </div>
    </section>
  );
}
