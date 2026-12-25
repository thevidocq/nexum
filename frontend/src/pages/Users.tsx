import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Organization, Link, TenantRole, User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { readAgainOnConflict } from "../components/conflict";
import { ErrorAlert, useToast } from "../components/Feedback";
import { Icon } from "../components/Icon";
import { LinkBox, Modal } from "../components/Modal";
import { formatDateTime } from "../i18n";
import { PageHead } from "../layouts/Shell";
import { ConfirmButton } from "../components/ConfirmButton";

const ROLES: TenantRole[] = ["tenant_admin", "soc_lead", "analyst", "viewer"];
const TENANT_WIDE: TenantRole[] = ["tenant_admin", "soc_lead"];

export function StatusTag({ user }: { user: User }) {
  const { t } = useTranslation();
  if (user.locked) return <span className="tag danger">{t("users.locked")}</span>;
  // Colour only for what needs attention: a disabled account. Active and invited are normal states.
  const cls = user.status === "disabled" ? "danger" : "";
  return <span className={`tag ${cls}`}>{t(`users.status_${user.status}`)}</span>;
}

export function Users() {
  const { t } = useTranslation();
  const { can, me } = useAuth();
  const users = useQuery({ queryKey: ["users"], queryFn: () => api.get<User[]>("/api/v1/users") });
  const organizations = useQuery({ queryKey: ["organizations"], queryFn: () => api.get<Organization[]>("/api/v1/organizations") });
  const [editing, setEditing] = useState<User | "new" | null>(null);
  const manage = can("user.manage");
  const names = new Map(organizations.data?.map((c) => [c.id, c.name]));

  const scopeText = (u: User) => {
    if (u.role === "tenant_admin" || u.role === "soc_lead" || u.all_organizations) return t("users.all_organizations");
    if (!u.organization_ids.length) return t("users.no_organizations");
    return u.organization_ids.map((id) => names.get(id) ?? "?").join(", ");
  };

  return (
    <>
      <PageHead crumb={t("nav.administration")} title={t("users.title")}>
        {manage && (
          <button className="btn primary" type="button" onClick={() => setEditing("new")}>
            <Icon name="plus" /> {t("users.invite")}
          </button>
        )}
      </PageHead>
      <section className="panel">
        <ErrorAlert error={users.error} />
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>{t("users.name")}</th>
                <th>{t("users.email")}</th>
                <th>{t("users.role")}</th>
                <th>{t("users.organizations")}</th>
                <th>{t("users.mfa")}</th>
                <th>{t("common.status")}</th>
                <th>{t("users.last_login")}</th>
              </tr>
            </thead>
            <tbody>
              {users.data?.map((u) => (
                <tr key={u.id} className={manage ? "clickable" : ""} onClick={manage ? () => setEditing(u) : undefined}>
                  <td className="nowrap" style={{ fontWeight: 500 }}>{manage ? <button type="button" className="cell-link" onClick={(e) => { e.stopPropagation(); setEditing(u); }}>{u.display_name}</button> : u.display_name}{u.id === me?.id && <span className="muted"> · {t("users.you")}</span>}</td>
                  <td className="mono muted">{u.email}</td>
                  <td>{t(`roles.${u.role}`)}</td>
                  <td className="muted" style={{ maxWidth: 260, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{scopeText(u)}</td>
                  <td>{u.mfa_required ? (u.mfa_enabled ? <span className="tag">{t("users.mfa_on")}</span> : <span className="tag warn">{t("users.mfa_pending")}</span>) : <span className="tag">{t("users.mfa_exempt")}</span>}</td>
                  <td><StatusTag user={u} /></td>
                  <td className="mono muted">{formatDateTime(u.last_login_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {editing && <UserForm user={editing === "new" ? null : editing} organizations={organizations.data ?? []} onClose={() => setEditing(null)} />}
    </>
  );
}

function UserForm({ user, organizations, onClose }: { user: User | null; organizations: Organization[]; onClose: () => void }) {
  const { t } = useTranslation();
  const { me, refresh } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const self = user?.id === me?.id;
  const [email, setEmail] = useState(user?.email ?? "");
  const [name, setName] = useState(user?.display_name ?? "");
  const [role, setRole] = useState<TenantRole>((user?.role as TenantRole) ?? "analyst");
  const [all, setAll] = useState(user?.all_organizations ?? false);
  const [ids, setIds] = useState<string[]>(user?.organization_ids ?? []);
  const [mfaRequired, setMfaRequired] = useState(user?.mfa_required ?? true);
  const [link, setLink] = useState<Link | null>(null);
  const wide = TENANT_WIDE.includes(role);

  const done = (msg: string) => {
    void qc.invalidateQueries({ queryKey: ["users"] });
    if (self) void refresh();  // the own name, in the sidebar
    toast.success(msg);
  };

  const stale = readAgainOnConflict(qc, ["users"]);
  const save = useMutation({
    mutationFn: async () => {
      if (!user) {
        const res = await api.post<{ invitation: Link }>("/api/v1/users", {
          email, display_name: name, role, all_organizations: all, organization_ids: wide || all ? [] : ids,
        });
        return res.invitation;
      }
      await api.patch(`/api/v1/users/${user.id}`, {
        version: user.version, display_name: name,
        ...(self ? {} : { role, mfa_required: mfaRequired, all_organizations: all, organization_ids: wide || all ? [] : ids }),
      });
      return null;
    },
    onSuccess: (inv) => {
      done(user ? t("common.saved") : t("users.invited"));
      if (inv) setLink(inv);
      else onClose();
    },
    onError: stale,
  });

  const action = useMutation({
    mutationFn: async (kind: "reset-mfa" | "reset-link" | "invitation" | "disable" | "enable") => {
      if (!user) return null;
      if (kind === "disable" || kind === "enable") {
        await api.patch(`/api/v1/users/${user.id}`, { version: user.version, status: kind === "disable" ? "disabled" : "active" });
        return null;
      }
      if (kind === "reset-mfa") {
        await api.post(`/api/v1/users/${user.id}/reset-mfa`);
        return null;
      }
      return api.post<Link>(`/api/v1/users/${user.id}/${kind}`);
    },
    onSuccess: (res) => {
      done(t("common.saved"));
      if (res) setLink(res);
      else onClose();
    },
    onError: stale,
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };

  if (link) {
    return (
      <Modal title={t("users.link_title")} onClose={onClose} footer={<button className="btn primary" type="button" onClick={onClose}>{t("common.done")}</button>}>
        <p className="muted" style={{ margin: 0 }}>{t("users.link_text")}</p>
        <LinkBox url={link.url} expiresAt={link.expires_at} />
      </Modal>
    );
  }

  return (
    <Modal
      title={user ? t("users.edit_title", { name: user.display_name }) : t("users.invite")}
      onClose={onClose}
      footer={
        <>
          <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn primary" type="submit" form="user-form" disabled={save.isPending}>
            {user ? t("common.save") : t("users.send_invite")}
          </button>
        </>
      }
    >
      <form id="user-form" onSubmit={submit} style={{ display: "contents" }}>
        <ErrorAlert error={save.error ?? action.error} />
        {!user && (
          <label className="field">
            <span>{t("users.email")}</span>
            <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
        )}
        <label className="field">
          <span>{t("users.name")}</span>
          <input className="input" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("users.role")}</span>
          <select className="input" value={role} disabled={self} onChange={(e) => setRole(e.target.value as TenantRole)}>
            {ROLES.map((r) => <option key={r} value={r}>{t(`roles.${r}`)}</option>)}
          </select>
          <span className="hint">{t(`roles.${role}_hint`)}</span>
        </label>
        {!wide && (
          <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }} disabled={self}>
            <span>{t("users.organizations")}</span>
            <label className="check"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> {t("users.all_organizations_future")}</label>
            {!all && (
              <div style={{ maxHeight: 180, overflowY: "auto", border: "1px solid var(--border)", borderRadius: 6, padding: 8, display: "grid", gap: 6 }}>
                {organizations.length === 0 && <span className="muted">{t("users.no_organizations_defined")}</span>}
                {organizations.map((c) => (
                  <label key={c.id} className="check">
                    <input type="checkbox" checked={ids.includes(c.id)}
                      onChange={(e) => setIds(e.target.checked ? [...ids, c.id] : ids.filter((x) => x !== c.id))} />
                    {c.name} <span className="mono muted">{c.code}</span>
                  </label>
                ))}
              </div>
            )}
          </fieldset>
        )}
        {user && !self && (
          <label className="check">
            <input type="checkbox" checked={mfaRequired} onChange={(e) => setMfaRequired(e.target.checked)} /> {t("users.mfa_required")}
          </label>
        )}
        {user && !mfaRequired && <div className="alert info">{t("users.mfa_exempt_warning")}</div>}
      </form>
      {user && !self && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, borderTop: "1px solid var(--border)", paddingTop: 14 }}>
          {user.status === "invited" && <button className="btn small" type="button" onClick={() => action.mutate("invitation")}>{t("users.new_invite_link")}</button>}
          {user.status === "active" && <button className="btn small" type="button" onClick={() => action.mutate("reset-link")}>{t("users.reset_link")}</button>}
          {user.mfa_enabled && <ConfirmButton className="btn small" label={t("users.reset_mfa")} disabled={action.isPending}
            onConfirm={() => action.mutate("reset-mfa")} />}
          {/* An invitation is withdrawn by disabling the user: the link stops working. */}
          {(user.status === "active" || user.status === "invited") && <ConfirmButton disabled={action.isPending}
            label={user.status === "invited" ? t("users.withdraw_invitation") : t("users.disable")}
            onConfirm={() => action.mutate("disable")} />}
          {user.status === "disabled" && <button className="btn small" type="button" onClick={() => action.mutate("enable")}>{t("users.enable")}</button>}
        </div>
      )}
    </Modal>
  );
}
