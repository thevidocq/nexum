import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { useToast } from "./Feedback";
import { PoolDialog } from "./PoolDialog";
import { POOLS_KEY, type OrgPool } from "./pools";

/** Create / edit / delete a personal organization pool, with the dialog. `edit` is "new", a pool, or null (closed).
 *  A new or edited pool becomes the active filter; deleting clears the filter only when that pool was the active one. */
export function PoolManager({ edit, activeId, organizations, onClose, onSelect }: {
  edit: OrgPool | "new" | null;
  activeId: string;
  organizations: { id: string; name: string }[];
  onClose: () => void;
  onSelect: (poolId: string | null) => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const pool = edit === "new" || edit === null ? null : edit;
  // The list is updated before the selection: the queue must find the pool it is asked to filter by.
  const replace = (id: string, by: OrgPool[]) => qc.setQueryData<OrgPool[]>(POOLS_KEY, (all) =>
    [...(all ?? []).filter((p) => p.id !== id), ...by].sort((a, b) => a.name.localeCompare(b.name)));
  const reload = () => void qc.invalidateQueries({ queryKey: POOLS_KEY });
  const save = useMutation({
    mutationFn: (b: { name: string; ids: string[] }) => pool
      ? api.patch<OrgPool>(`/api/v1/account/pools/${pool.id}`, { version: pool.version, name: b.name, organization_ids: b.ids })
      : api.post<OrgPool>("/api/v1/account/pools", { name: b.name, organization_ids: b.ids }),
    onSuccess: (p) => { replace(p.id, [p]); onSelect(p.id); onClose(); },
    onSettled: reload,
  });
  const remove = useMutation({
    mutationFn: (p: OrgPool) => api.del(`/api/v1/account/pools/${p.id}`),
    onSuccess: (_, p) => {
      if (p.id === activeId) onSelect(null);
      replace(p.id, []);
      onClose();
      toast.success(t("pools.deleted", { name: p.name }));
    },
    onSettled: reload,
  });
  // The error of a save or a deletion goes with the dialog it was shown in.
  const close = () => { save.reset(); remove.reset(); onClose(); };
  if (edit === null) return null;
  return (
    <PoolDialog pool={pool} organizations={organizations} pending={save.isPending || remove.isPending}
      error={save.error ?? remove.error} onSave={(name, ids) => save.mutate({ name, ids })}
      onDelete={pool ? () => remove.mutate(pool) : undefined} onClose={close} />
  );
}
