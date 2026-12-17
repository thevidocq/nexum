import type { ReactNode } from "react";

/** A panel of the AI settings, with what the level does with it (inherited or customized) on the right. */
export function Section({ title, head, children, wide }: {
  title: string; head: ReactNode; children: ReactNode; wide?: boolean;
}) {
  return (
    <section className={wide ? "panel ai-wide" : "panel"}>
      <div className="panel-head">{title}{head && <span className="ph-right">{head}</span>}</div>
      <div className="panel-body stack">{children}</div>
    </section>
  );
}

export function Check({ label, hint, checked, disabled, onChange }: {
  label: string; hint?: string; checked: boolean; disabled?: boolean; onChange: (v: boolean) => void;
}) {
  return (
    <div>
      <label className="check"><input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} /> {label}</label>
      {hint && <div className="muted check-hint">{hint}</div>}
    </div>
  );
}
