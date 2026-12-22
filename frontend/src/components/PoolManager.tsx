import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useToast } from "./Feedback";
import type { OrgPool } from "./FilterMenu";
import { PoolDialog } from "./PoolDialog";

/** Create / edit / delete a personal organization pool, with the dialog. `edit` is "new", a pool, or null (closed).
 *  On change, the caller is told the selected pool id (a new or edited pool becomes the active filter; a deleted one
 *  clears it). */
export function PoolManager({ edit, organizations, onClose, onSelect }: {
  edit: OrgPool | "new" | null;
  organizations: { id: string; name: string }[];
  onClose: () => void;
  onSelect: (poolId: string | null) => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const pool = edit === "new" || edit === null ? null : edit;
  const after = (id: string | null) => {
    void qc.invalidateQueries({ queryKey: ["org-pools"] });
    onSelect(id);
    onClose();
  };
  const save = useMutation({
    mutationFn: (b: { name: string; ids: string[] }) => pool
      ? api.patch<OrgPool>(`/api/v1/account/pools/${pool.id}`, { name: b.name, organization_ids: b.ids })
      : api.post<OrgPool>("/api/v1/account/pools", { name: b.name, organization_ids: b.ids }),
    onSuccess: (p) => after(p.id),
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/v1/account/pools/${pool!.id}`),
    onSuccess: () => { after(null); toast.success(""); },
  });
  if (edit === null) return null;
  return (
    <PoolDialog pool={pool} organizations={organizations} pending={save.isPending || remove.isPending}
      error={save.error ?? remove.error} onSave={(name, ids) => save.mutate({ name, ids })}
      onDelete={pool ? () => remove.mutate() : undefined} onClose={onClose} />
  );
}
