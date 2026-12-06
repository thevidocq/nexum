import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { LoginStep } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ErrorAlert } from "../components/Feedback";
import { Wordmark } from "../components/Icon";
import { LanguageChoice } from "../components/LanguageChoice";

export function SignIn() {
  const { t } = useTranslation();
  const { refresh } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [step, setStep] = useState<LoginStep | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const submitPassword = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.post<LoginStep>("/api/v1/auth/login", { email, password });
      if (res.step === "done") await refresh();
      else setStep(res);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const submitCode = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post<LoginStep>("/api/v1/auth/mfa", { challenge: step?.challenge, code: code.replace(/\s/g, "") });
      setPassword("");
      await refresh();
    } catch (err) {
      setError(err);
      setCode("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-page">
      <Wordmark />
      {!step && (
        <form className="auth-card" onSubmit={submitPassword}>
          <h1>{t("signin.title")}</h1>
          <ErrorAlert error={error} />
          <label className="field">
            <span>{t("signin.email")}</span>
            <input className="input" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label className="field">
            <span>{t("signin.password")}</span>
            <input className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          <button className="btn primary" type="submit" disabled={busy}>{t("signin.continue")}</button>
          <span className="hint muted">{t("signin.forgot_hint")}</span>
        </form>
      )}
      {step && (
        <form className="auth-card" onSubmit={submitCode}>
          <h1>{step.enroll ? t("signin.enroll_title") : t("signin.code_title")}</h1>
          <ErrorAlert error={error} />
          {step.enroll && (
            <>
              <p className="muted" style={{ margin: 0 }}>{t("signin.enroll_text")}</p>
              {step.qr_svg && <div className="qr" dangerouslySetInnerHTML={{ __html: step.qr_svg }} aria-label={t("signin.qr_label")} role="img" />}
              <label className="field">
                <span>{t("signin.manual_key")}</span>
                <input className="input mono" readOnly value={step.secret ?? ""} onFocus={(e) => e.currentTarget.select()} />
              </label>
            </>
          )}
          <label className="field">
            <span>{t("signin.code")}</span>
            <input className="input mono" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]{6,7}" maxLength={7}
              required autoFocus value={code} onChange={(e) => setCode(e.target.value)} />
          </label>
          <button className="btn primary" type="submit" disabled={busy}>
            {step.enroll ? t("signin.activate") : t("signin.verify")}
          </button>
          <button className="btn ghost" type="button" onClick={() => { setStep(null); setCode(""); setError(null); }}>
            {t("common.back")}
          </button>
        </form>
      )}
      <LanguageChoice />
    </div>
  );
}
