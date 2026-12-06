import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { ErrorAlert } from "../components/Feedback";
import { Wordmark } from "../components/Icon";
import { setLanguage } from "../i18n";
import { LanguageOptions } from "../components/LanguageOptions";

/** The token travels in the URL fragment: it never reaches server logs or Referer headers. */
function tokenFromHash(): string {
  return new URLSearchParams(location.hash.slice(1)).get("token") ?? "";
}

export function passwordProblems(pw: string): string[] {
  const out: string[] = [];
  if (pw.length < 12) out.push("password.rule_length");
  if (pw.toLowerCase() === pw || pw.toUpperCase() === pw) out.push("password.rule_case");
  if (!/\d/.test(pw)) out.push("password.rule_digit");
  return out;
}

export function TokenPassword({ mode }: { mode: "invite" | "reset" }) {
  const { t, i18n } = useTranslation();
  const token = useMemo(tokenFromHash, []);
  const [who, setWho] = useState<{ email: string; display_name: string } | null>(null);
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (mode === "invite" && token) {
      api.get<{ email: string; display_name: string }>(`/api/v1/auth/invitations/${encodeURIComponent(token)}`)
        .then(setWho).catch(setError);
    }
  }, [mode, token]);

  const problems = passwordProblems(password);
  const mismatch = repeat.length > 0 && repeat !== password;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (problems.length || mismatch) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(mode === "invite" ? "/api/v1/auth/invitations/accept" : "/api/v1/auth/password-reset", mode === "invite" ? { token, password, language: i18n.language } : { token, password });
      history.replaceState(null, "", location.pathname);
      setDone(true);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-page">
      <Wordmark />
      <form className="auth-card" onSubmit={submit}>
        <h1>{mode === "invite" ? t("password.invite_title") : t("password.reset_title")}</h1>
        {who && <p className="muted" style={{ margin: 0 }}>{t("password.invite_for", { name: who.display_name, email: who.email })}</p>}
        <ErrorAlert error={error} />
        {done ? (
          <>
            <div className="alert success">{t("password.done")}</div>
            <Link className="btn primary" to="/">{t("signin.title")}</Link>
          </>
        ) : (
          <>
            {mode === "invite" && (
              <label className="field">
                <span>{t("account.language")}</span>
                <select className="input" value={i18n.language} onChange={(e) => setLanguage(e.target.value)}>
                  <LanguageOptions />
                </select>
              </label>
            )}
            <label className="field">
              <span>{t("password.new")}</span>
              <input className="input" type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            </label>
            <label className="field">
              <span>{t("password.repeat")}</span>
              <input className="input" type="password" autoComplete="new-password" required value={repeat} onChange={(e) => setRepeat(e.target.value)} />
              {mismatch && <span className="hint" style={{ color: "var(--danger-text)" }}>{t("password.mismatch")}</span>}
            </label>
            <ul className="muted" style={{ margin: 0, paddingLeft: 18, fontSize: 12 }}>
              {["password.rule_length", "password.rule_case", "password.rule_digit"].map((k) => (
                <li key={k} style={{ color: password && !problems.includes(k) ? "var(--ok-text)" : undefined }}>{t(k)}</li>
              ))}
            </ul>
            <button className="btn primary" type="submit" disabled={busy || !token || problems.length > 0 || mismatch}>
              {t("password.save")}
            </button>
          </>
        )}
      </form>
    </div>
  );
}
