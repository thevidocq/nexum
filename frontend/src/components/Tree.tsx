import { type MouseEvent, type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";

/** A tree of rows joined by dashed branches. */
export function Tree({ children }: { children: ReactNode }) {
  return <ul className="tree">{children}</ul>;
}

/** One node: its row and, when it has a branch, the way to open it (the whole row, but its links and buttons). */
export function TreeNode({ row, name, open: start = false, className, children }: {
  row: ReactNode; name: string; open?: boolean; className?: string; children?: ReactNode;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(start);
  const branch = !!children;
  const toggle = (e: MouseEvent) => {
    if (!(e.target as HTMLElement).closest("a, button:not(.tree-toggle)")) setOpen(!open);
  };
  return (
    <li className={className}>
      <div className={`tree-row${branch ? " parent" : ""}`} onClick={branch ? toggle : undefined}>
        {branch ? <button type="button" className="tree-toggle" aria-expanded={open}
          aria-label={t(open ? "common.collapse_name" : "common.expand_name", { name })}>{open ? "−" : "+"}</button> : <span className="tree-leaf" />}
        {row}
      </div>
      {open && branch && <ul>{children}</ul>}
    </li>
  );
}
