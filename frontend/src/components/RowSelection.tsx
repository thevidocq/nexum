import { useState } from "react";

/** The rows selected in a list (alarm queue, case list): kept while it refreshes, cleared when what it shows changes. */
export function useSelection() {
  const [selected, setSelected] = useState<Set<string>>(new Set());
  return {
    selected,
    clear: () => setSelected(new Set()),
    all: (ids: string[]) => setSelected(new Set(ids)),
    toggle: (id: string) => setSelected((was) => {
      const next = new Set(was);
      if (!next.delete(id)) next.add(id);
      return next;
    }),
  };
}

export type Selection = ReturnType<typeof useSelection>;

/** The heading's checkbox: every row shown, or none. */
export function SelectAll({ ids, selection, label }: { ids: string[]; selection: Selection; label: string }) {
  return (
    <th className="select-cell"><input type="checkbox" aria-label={label} title={label}
      checked={ids.length > 0 && ids.every((id) => selection.selected.has(id))}
      onChange={(e) => (e.target.checked ? selection.all(ids) : selection.clear())} /></th>
  );
}

export function SelectRow({ id, selection, label }: { id: string; selection: Selection; label: string }) {
  return (
    <td className="select-cell" onClick={(e) => e.stopPropagation()}>
      <input type="checkbox" aria-label={label} checked={selection.selected.has(id)} onChange={() => selection.toggle(id)} /></td>
  );
}
