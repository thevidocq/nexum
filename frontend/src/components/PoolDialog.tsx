import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { OrgPool } from "./FilterMenu";
import { ErrorAlert } from "./Feedback";
import { Modal } from "./Modal";

/** Create or edit a personal organization pool: a name and the organizations it contains. */
export function PoolDialog({ pool, organizations, pending, error, onSave, onDelete, onClose }: {
  pool: OrgPool | null;
  organizations: { id: string; name: string }[];
  pending: boolean; error: unknown;
  onSave: (name: string, organizationIds: string[]) => void;
  onDelete?: () => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [name, setName] = useState(pool?.name ?? "");
  const [ids, setIds] = useState<Set<string>>(new Set(pool?.organization_ids ?? []));
  const toggle = (id: string) => setIds((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const ready = name.trim().length > 0 && ids.size > 0;
  return (
    <Modal title={pool ? t("pools.edit_title") : t("pools.new_title")} onClose={onClose} footer={<>
      {onDelete && <button className="btn danger-ghost" type="button" onClick={onDelete} style={{ marginRight: "auto" }}>{t("common.delete")}</button>}
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="button" disabled={pending || !ready}
        onClick={() => onSave(name.trim(), [...ids])}>{t("common.save")}</button>
    </>}>
      <ErrorAlert error={error} />
      <label className="field"><span>{t("pools.name")}</span>
        <input className="input" maxLength={60} value={name} autoFocus placeholder={t("pools.name_ph")}
          onChange={(e) => setName(e.target.value)} /></label>
      <div className="field"><span>{t("pools.organizations", { count: ids.size })}</span>
        <div className="pool-orgs">
          {organizations.map((o) => (
            <label key={o.id} className="pool-org">
              <input type="checkbox" checked={ids.has(o.id)} onChange={() => toggle(o.id)} />
              <span>{o.name}</span>
            </label>
          ))}
        </div>
      </div>
    </Modal>
  );
}
