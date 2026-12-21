import type { ReactNode } from "react";

/** One setting: its name and what it does on the left, the control on the right (as Settings › AI analysis). */
export function SetRow({ label, desc, children, wide, top }: { label: ReactNode; desc?: ReactNode; children: ReactNode; wide?: boolean; top?: boolean }) {
  return (
    <div className={`set-row${wide ? " wide" : ""}${top ? " top" : ""}`}>
      <div className="set-label"><div className="lbl">{label}</div>{desc && <div className="desc">{desc}</div>}</div>
      <div className="set-ctl">{children}</div>
    </div>
  );
}
