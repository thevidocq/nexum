import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Customer } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { ErrorAlert, useToast } from "../components/Feedback";
import { Icon } from "../components/Icon";
import { Modal } from "../components/Modal";
import { PageHead } from "../layouts/Shell";

export function Customers() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["customers"], queryFn: () => api.get<Customer[]>("/api/v1/customers") });
  const [editing, setEditing] = useState<Customer | "new" | null>(null);
  const manage = can("customer.manage");

  return (
    <>
      <PageHead crumb={t("nav.administration")} title={t("customers.title")}>
        {manage && (
          <button className="btn primary" type="button" onClick={() => setEditing("new")}>
            <Icon name="plus" /> {t("customers.new")}
          </button>
        )}
      </PageHead>
      <section className="panel">
        <ErrorAlert error={q.error} />
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>{t("customers.name")}</th>
                <th>{t("customers.code")}</th>
                <th>{t("customers.description")}</th>
                <th>{t("common.status")}</th>
                {manage && <th />}
              </tr>
            </thead>
            <tbody>
              {q.data?.map((c) => (
                <tr key={c.id}>
                  <td style={{ fontWeight: 500 }}>{c.name}</td>
                  <td className="mono">{c.code}</td>
                  <td className="muted">{c.description ?? "—"}</td>
                  <td><span className={`tag ${c.active ? "ok" : ""}`}>{c.active ? t("common.active") : t("common.inactive")}</span></td>
                  {manage && (
                    <td className="actions">
                      <button className="btn small" type="button" onClick={() => setEditing(c)}>{t("common.edit")}</button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          {q.data?.length === 0 && <div className="empty">{t("customers.empty")}</div>}
        </div>
      </section>
      {editing && <CustomerForm customer={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function CustomerForm({ customer, onClose }: { customer: Customer | null; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(customer?.name ?? "");
  const [code, setCode] = useState(customer?.code ?? "");
  const [description, setDescription] = useState(customer?.description ?? "");
  const [active, setActive] = useState(customer?.active ?? true);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const save = useMutation({
    mutationFn: () =>
      customer
        ? api.patch(`/api/v1/customers/${customer.id}`, { version: customer.version, name, code, description, active })
        : api.post("/api/v1/customers", { name, code, description: description || null }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["customers"] });
      toast.success(t("common.saved"));
      onClose();
    },
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/v1/customers/${customer!.id}`),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["customers"] });
      toast.success(t("customers.deleted"));
      onClose();
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };

  return (
    <Modal
      title={customer ? t("customers.edit_title") : t("customers.new")}
      onClose={onClose}
      footer={
        <>
          {customer && (
            confirmDelete ? (
              <button className="btn danger" type="button" style={{ marginRight: "auto" }} onClick={() => remove.mutate()} disabled={remove.isPending}>
                {t("customers.confirm_delete")}
              </button>
            ) : (
              <button className="btn danger" type="button" style={{ marginRight: "auto" }} onClick={() => setConfirmDelete(true)}>
                {t("common.delete")}
              </button>
            )
          )}
          <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn primary" type="submit" form="customer-form" disabled={save.isPending}>{t("common.save")}</button>
        </>
      }
    >
      <form id="customer-form" onSubmit={submit} style={{ display: "contents" }}>
        <ErrorAlert error={save.error ?? remove.error} />
        <label className="field">
          <span>{t("customers.name")}</span>
          <input className="input" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("customers.code")}</span>
          <input className="input mono" required maxLength={24} value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} />
          <span className="hint">{t("customers.code_hint")}</span>
        </label>
        <label className="field">
          <span>{t("customers.description")}</span>
          <textarea className="input" rows={3} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        {customer && (
          <label className="check">
            <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> {t("common.active")}
          </label>
        )}
        {confirmDelete && <div className="alert error">{t("customers.delete_warning")}</div>}
      </form>
    </Modal>
  );
}
