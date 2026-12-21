import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { SetRow } from "./SetRow";

/** Who the user is (read only) and the display name. */
export function ProfilePanel() {
  const { t } = useTranslation();
  const { me, refresh } = useAuth();
  const toast = useToast();
  const [name, setName] = useState(me?.display_name ?? "");
  const save = useMutation({
    mutationFn: () => api.patch("/api/v1/account", { display_name: name.trim() }),
    onSuccess: async () => { await refresh(); toast.success(t("common.saved")); },
  });
  if (!me) return null;
  const changed = name.trim() !== me.display_name && name.trim().length > 0;
  return (
    <section className="panel">
      <div className="panel-head">{t("account.profile")}</div>
      <ErrorAlert error={save.error} />
      <div className="set-rows">
        <SetRow label={t("users.email")} desc={t("account.email_desc")}><span className="set-fixed mono">{me.email}</span></SetRow>
        <SetRow label={t("users.role")}><span className="set-fixed">{t(`roles.${me.role}`)}</span></SetRow>
        {me.tenant_name && <SetRow label={t("account.tenant")}><span className="set-fixed">{me.tenant_name}</span></SetRow>}
        <SetRow label={t("users.name")} desc={t("account.name_desc")}>
          <form className="name-form" onSubmit={(e: FormEvent) => { e.preventDefault(); if (changed) save.mutate(); }}>
            <input className="input" required maxLength={120} value={name} aria-label={t("users.name")}
              onChange={(e) => setName(e.target.value)} />
            <button className="btn primary" type="submit" disabled={!changed || save.isPending}>{t("common.save")}</button>
          </form>
        </SetRow>
      </div>
    </section>
  );
}
