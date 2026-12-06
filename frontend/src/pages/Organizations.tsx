import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Organization } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ErrorAlert, useToast } from "../components/Feedback";
import { Icon } from "../components/Icon";
import { Modal } from "../components/Modal";
import { PageHead } from "../layouts/Shell";

export function Organizations() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["organizations"], queryFn: () => api.get<Organization[]>("/api/v1/organizations") });
  const [editing, setEditing] = useState<Organization | "new" | null>(null);
  const manage = can("organization.manage");

  return (
    <>
      <PageHead crumb={t("nav.administration")} title={t("organizations.title")}>
        {manage && (
          <button className="btn primary" type="button" onClick={() => setEditing("new")}>
            <Icon name="plus" /> {t("organizations.new")}
          </button>
        )}
      </PageHead>
      <section className="panel">
        <ErrorAlert error={q.error} />
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>{t("organizations.name")}</th>
                <th>{t("organizations.code")}</th>
                <th>{t("organizations.description")}</th>
                <th>{t("common.status")}</th>
              </tr>
            </thead>
            <tbody>
              {q.data?.map((c) => (
                <tr key={c.id} className={manage ? "clickable" : ""} onClick={manage ? () => setEditing(c) : undefined}>
                  <td style={{ fontWeight: 500 }}>{manage ? <button type="button" className="cell-link" onClick={(e) => { e.stopPropagation(); setEditing(c); }}>{c.name}</button> : c.name}</td>
                  <td className="mono">{c.code}</td>
                  <td className="muted">{c.description ?? "—"}</td>
                  <td><span className={`tag ${c.active ? "" : "warn"}`}>{c.active ? t("common.active") : t("common.inactive")}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
          {q.data?.length === 0 && <div className="empty">{t("organizations.empty")}</div>}
        </div>
      </section>
      {editing && <OrganizationForm organization={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function OrganizationForm({ organization, onClose }: { organization: Organization | null; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(organization?.name ?? "");
  const [code, setCode] = useState(organization?.code ?? "");
  const [description, setDescription] = useState(organization?.description ?? "");
  const [active, setActive] = useState(organization?.active ?? true);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const save = useMutation({
    mutationFn: () =>
      organization
        ? api.patch(`/api/v1/organizations/${organization.id}`, { version: organization.version, name, code, description, active })
        : api.post("/api/v1/organizations", { name, code, description: description || null }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["organizations"] });
      toast.success(t("common.saved"));
      onClose();
    },
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/v1/organizations/${organization!.id}`),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["organizations"] });
      toast.success(t("organizations.deleted"));
      onClose();
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };

  return (
    <Modal
      title={organization ? t("organizations.edit_title") : t("organizations.new")}
      onClose={onClose}
      footer={
        <>
          {organization && (
            confirmDelete ? (
              <button className="btn danger" type="button" style={{ marginRight: "auto" }} onClick={() => remove.mutate()} disabled={remove.isPending}>
                {t("organizations.confirm_delete")}
              </button>
            ) : (
              <button className="btn danger" type="button" style={{ marginRight: "auto" }} onClick={() => setConfirmDelete(true)}>
                {t("common.delete")}
              </button>
            )
          )}
          <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn primary" type="submit" form="organization-form" disabled={save.isPending}>{t("common.save")}</button>
        </>
      }
    >
      <form id="organization-form" onSubmit={submit} style={{ display: "contents" }}>
        <ErrorAlert error={save.error ?? remove.error} />
        <label className="field">
          <span>{t("organizations.name")}</span>
          <input className="input" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("organizations.code")}</span>
          <input className="input mono" required maxLength={24} value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} />
          <span className="hint">{t("organizations.code_hint")}</span>
        </label>
        <label className="field">
          <span>{t("organizations.description")}</span>
          <textarea className="input" rows={3} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        {organization && (
          <label className="check">
            <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> {t("common.active")}
          </label>
        )}
        {confirmDelete && <div className="alert error">{t("organizations.delete_warning")}</div>}
      </form>
    </Modal>
  );
}
