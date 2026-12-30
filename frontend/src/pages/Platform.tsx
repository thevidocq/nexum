import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Language, Link, Tenant, User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { readAgainOnConflict } from "../components/conflict";
import { ErrorAlert, useToast } from "../components/Feedback";
import { Icon } from "../components/Icon";
import { LinkBox, Modal } from "../components/Modal";
import { formatDateTime } from "../i18n";
import { PageHead } from "../layouts/Shell";
import { AdministratorDialog, StatusTag } from "./UserActions";
import { LanguageOptions } from "../components/LanguageOptions";
import { ConfirmButton } from "../components/ConfirmButton";

export function Tenants() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["tenants"], queryFn: () => api.get<Tenant[]>("/api/v1/platform/tenants") });
  const [creating, setCreating] = useState(false);
  const [open, setOpen] = useState<Tenant | null>(null);

  return (
    <>
      <PageHead crumb={t("nav.platform")} title={t("tenants.title")}>
        <button className="btn primary" type="button" onClick={() => setCreating(true)}>
          <Icon name="plus" /> {t("tenants.new")}
        </button>
      </PageHead>
      <section className="panel">
        <ErrorAlert error={q.error} />
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>{t("tenants.name")}</th>
                <th>{t("tenants.slug")}</th>
                <th>{t("tenants.language")}</th>
                <th style={{ textAlign: "right" }}>{t("tenants.users")}</th>
                <th style={{ textAlign: "right" }}>{t("tenants.organizations")}</th>
                <th>{t("common.status")}</th>
                <th>{t("tenants.created")}</th>
              </tr>
            </thead>
            <tbody>
              {q.data?.map((x) => (
                <tr key={x.id} className="clickable" onClick={() => setOpen(x)}>
                  <td style={{ fontWeight: 500 }}><button type="button" className="cell-link" onClick={(e) => { e.stopPropagation(); setOpen(x); }}>{x.name}</button>{x.simulated && <span className="muted" style={{ fontWeight: 400 }}> · {t("common.simulated")}</span>}</td>
                  <td className="mono muted">{x.slug}</td>
                  <td>{x.default_language.toUpperCase()}</td>
                  <td className="mono" style={{ textAlign: "right" }}>{x.users}</td>
                  <td className="mono" style={{ textAlign: "right" }}>{x.organizations}</td>
                  <td><span className={`tag ${x.status === "active" ? "" : "danger"}`}>{t(`tenants.status_${x.status}`)}</span></td>
                  <td className="mono muted">{formatDateTime(x.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {q.data?.length === 0 && <div className="empty">{t("tenants.empty")}</div>}
        </div>
      </section>
      {creating && <TenantCreate onClose={() => setCreating(false)} />}
      {open && <TenantManage tenant={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function TenantCreate({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [form, setForm] = useState({ name: "", slug: "", default_language: "en" as Language, admin_email: "", admin_name: "" });
  const [link, setLink] = useState<Link | null>(null);
  const create = useMutation({
    mutationFn: () => api.post<{ admin_invitation: Link }>("/api/v1/platform/tenants", form),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["tenants"] });
      setLink(res.admin_invitation);
    },
  });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };

  if (link) {
    return (
      <Modal title={t("tenants.created_title")} onClose={onClose} footer={<button className="btn primary" type="button" onClick={onClose}>{t("common.done")}</button>}>
        <p className="muted" style={{ margin: 0 }}>{t("tenants.created_text", { email: form.admin_email })}</p>
        <LinkBox url={link.url} expiresAt={link.expires_at} />
      </Modal>
    );
  }
  return (
    <Modal title={t("tenants.new")} onClose={onClose} footer={
      <>
        <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
        <button className="btn primary" type="submit" form="tenant-form" disabled={create.isPending}>{t("tenants.create")}</button>
      </>
    }>
      <form id="tenant-form" onSubmit={submit} style={{ display: "contents" }}>
        <ErrorAlert error={create.error} />
        <div className="grid-2">
          <label className="field"><span>{t("tenants.name")}</span>
            <input className="input" required minLength={2} maxLength={120} value={form.name} onChange={set("name")} /></label>
          <label className="field"><span>{t("tenants.slug")}</span>
            <input className="input mono" required pattern={"[a-z0-9][a-z0-9\\-]{1,38}[a-z0-9]"} value={form.slug}
              onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase() })} /></label>
        </div>
        <label className="field"><span>{t("tenants.language")}</span>
          <select className="input" value={form.default_language} onChange={set("default_language")}>
            <LanguageOptions />
          </select></label>
        <div className="sec muted" style={{ fontSize: 11, fontWeight: 600, textTransform: "uppercase", letterSpacing: ".06em" }}>{t("tenants.first_admin")}</div>
        <div className="grid-2">
          <label className="field"><span>{t("users.name")}</span>
            <input className="input" required value={form.admin_name} onChange={set("admin_name")} /></label>
          <label className="field"><span>{t("users.email")}</span>
            <input className="input" type="email" required value={form.admin_email} onChange={set("admin_email")} /></label>
        </div>
      </form>
    </Modal>
  );
}

function TenantManage({ tenant, onClose }: { tenant: Tenant; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const admins = useQuery({ queryKey: ["tenant-admins", tenant.id], queryFn: () => api.get<User[]>(`/api/v1/platform/tenants/${tenant.id}/admins`) });
  const [name, setName] = useState(tenant.name);
  const [lang, setLang] = useState<Language>(tenant.default_language);
  const [invite, setInvite] = useState({ email: "", display_name: "" });
  const [link, setLink] = useState<Link | null>(null);

  const update = useMutation({
    mutationFn: (status?: "active" | "suspended") =>
      api.patch(`/api/v1/platform/tenants/${tenant.id}`, { version: tenant.version, ...(status ? { status } : { name, default_language: lang }) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["tenants"] });
      toast.success(t("common.saved"));
      onClose();
    },
    onError: readAgainOnConflict(qc, ["tenants"]),
  });
  const addAdmin = useMutation({
    mutationFn: () => api.post<{ invitation: Link }>(`/api/v1/platform/tenants/${tenant.id}/admins`, invite),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["tenant-admins", tenant.id] });
      void qc.invalidateQueries({ queryKey: ["tenants"] });
      setLink(res.invitation);
    },
  });
  const [admin, setAdmin] = useState<User | null>(null);

  return (
    <Modal title={tenant.name} onClose={onClose} footer={
      <>
        {tenant.status === "active"
          ? <ConfirmButton className="btn danger" style={{ marginRight: "auto" }} label={t("tenants.suspend")}
            disabled={update.isPending} onConfirm={() => update.mutate("suspended")} />
          : <button className="btn" type="button" style={{ marginRight: "auto" }} disabled={update.isPending}
            onClick={() => update.mutate("active")}>{t("tenants.reactivate")}</button>}
        <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
        <button className="btn primary" type="button" onClick={() => update.mutate(undefined)} disabled={update.isPending}>{t("common.save")}</button>
      </>
    }>
      <ErrorAlert error={update.error ?? addAdmin.error} />
      {tenant.status === "active" && <span className="hint muted">{t("tenants.suspend_hint")}</span>}
      <div className="grid-2">
        <label className="field"><span>{t("tenants.name")}</span>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="field"><span>{t("tenants.language")}</span>
          <select className="input" value={lang} onChange={(e) => setLang(e.target.value as Language)}>
            <LanguageOptions />
          </select></label>
      </div>
      <div className="field">
        <span>{t("tenants.admins")}</span>
        <div className="panel">
          <table className="tbl"><tbody>
            {admins.data?.map((u) => (
              <tr key={u.id} className="clickable" onClick={() => setAdmin(u)}>
                <td><button type="button" className="cell-link" onClick={(e) => { e.stopPropagation(); setAdmin(u); }}>{u.display_name}</button><div className="mono muted" style={{ fontSize: 11 }}>{u.email}</div></td>
                <td><StatusTag user={u} /></td>
              </tr>
            ))}
          </tbody></table>
        </div>
      </div>
      {link ? <LinkBox url={link.url} expiresAt={link.expires_at} /> : (
        <form onSubmit={(e) => { e.preventDefault(); addAdmin.mutate(); }} style={{ display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
          <label className="field" style={{ flex: "1 1 140px" }}><span>{t("users.name")}</span>
            <input className="input" required value={invite.display_name} onChange={(e) => setInvite({ ...invite, display_name: e.target.value })} /></label>
          <label className="field" style={{ flex: "1 1 180px" }}><span>{t("users.email")}</span>
            <input className="input" type="email" required value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} /></label>
          <button className="btn" type="submit" disabled={addAdmin.isPending}>{t("tenants.add_admin")}</button>
        </form>
      )}
      {admin && <AdministratorDialog user={admin} listed={["tenant-admins", tenant.id]} onClose={() => setAdmin(null)} />}
    </Modal>
  );
}

export function SuperAdmins() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["super-admins"], queryFn: () => api.get<User[]>("/api/v1/platform/admins") });
  const [inviting, setInviting] = useState(false);
  const [form, setForm] = useState({ email: "", display_name: "" });
  const [link, setLink] = useState<Link | null>(null);
  const invite = useMutation({
    mutationFn: () => api.post<{ invitation: Link }>("/api/v1/platform/admins", form),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["super-admins"] });
      setLink(res.invitation);
    },
  });
  const { me } = useAuth();
  const [admin, setAdmin] = useState<User | null>(null);
  const close = () => { invite.reset(); setInviting(false); setLink(null); setForm({ email: "", display_name: "" }); };

  return (
    <>
      <PageHead crumb={t("nav.platform")} title={t("nav.super_admins")}>
        <button className="btn primary" type="button" onClick={() => setInviting(true)}><Icon name="plus" /> {t("users.invite")}</button>
      </PageHead>
      <section className="panel">
        <ErrorAlert error={q.error} />
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>{t("users.name")}</th><th>{t("users.email")}</th><th>{t("common.status")}</th><th>{t("users.last_login")}</th></tr></thead>
            <tbody>
              {q.data?.map((u) => (
                <tr key={u.id} className={u.id === me?.id ? "" : "clickable"} onClick={u.id === me?.id ? undefined : () => setAdmin(u)}>
                  <td style={{ fontWeight: 500 }}>{u.id === me?.id ? <>{u.display_name}<span className="muted"> · {t("users.you")}</span></>
                    : <button type="button" className="cell-link" onClick={(e) => { e.stopPropagation(); setAdmin(u); }}>{u.display_name}</button>}</td>
                  <td className="mono muted">{u.email}</td>
                  <td><StatusTag user={u} /></td>
                  <td className="mono muted">{formatDateTime(u.last_login_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {admin && <AdministratorDialog user={admin} listed={["super-admins"]} onClose={() => setAdmin(null)} />}
      {inviting && (
        <Modal title={link ? t("users.link_title") : t("users.invite")} onClose={close} footer={link
          ? <button className="btn primary" type="button" onClick={close}>{t("common.done")}</button>
          : <><button className="btn" type="button" onClick={close}>{t("common.cancel")}</button>
              <button className="btn primary" type="submit" form="sa-form" disabled={invite.isPending}>{t("users.send_invite")}</button></>}>
          {link ? <LinkBox url={link.url} expiresAt={link.expires_at} /> : (
            <form id="sa-form" onSubmit={(e) => { e.preventDefault(); invite.mutate(); }} style={{ display: "contents" }}>
              <ErrorAlert error={invite.error} />
              <label className="field"><span>{t("users.name")}</span>
                <input className="input" required value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></label>
              <label className="field"><span>{t("users.email")}</span>
                <input className="input" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
            </form>
          )}
        </Modal>
      )}
    </>
  );
}
