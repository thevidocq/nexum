import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import type { Organization } from "../../api/types";
import { readAgainOnConflict } from "../../components/conflict";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { Modal } from "../../components/Modal";

/** Create (organization null) or edit an organization. A new one opens its page. */
export function OrganizationForm({ organization, onClose }: { organization: Organization | null; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  // The version the form started from: the page behind is read again while someone writes, and a save on the newer
  // version would undo a colleague's change without a word.
  const [version] = useState(organization?.version);
  const [name, setName] = useState(organization?.name ?? "");
  const [code, setCode] = useState(organization?.code ?? "");
  const [description, setDescription] = useState(organization?.description ?? "");
  const [active, setActive] = useState(organization?.active ?? true);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const save = useMutation({
    mutationFn: () =>
      organization
        ? api.patch<Organization>(`/api/v1/organizations/${organization.id}`, { version, name, code, description, active })
        : api.post<Organization>("/api/v1/organizations", { name, code, description: description || null }),
    onSuccess: (saved) => {
      void qc.invalidateQueries({ queryKey: ["organizations"] });
      if (organization) qc.setQueryData(["organization", organization.id], saved);
      toast.success(t("common.saved"));
      onClose();
      if (!organization && saved) navigate(`/organizations/${saved.id}`);
    },
    onError: readAgainOnConflict(qc, ["organization", organization?.id], ["organizations"]),
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/v1/organizations/${organization!.id}`),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["organizations"] });
      toast.success(t("organizations.deleted"));
      onClose();
      navigate("/organizations", { replace: true });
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
            <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> {t("common.active_f")}
          </label>
        )}
        {!active && <div className="field"><span className="hint">{t("organizations.active_hint")}</span></div>}
        {confirmDelete && <div className="alert error">{t("organizations.delete_warning")}</div>}
      </form>
    </Modal>
  );
}
