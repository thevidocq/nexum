import { useId, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

/** Parts of the AI analysis settings: sections made of rows (what the setting does on the left, its control on the
 *  right) and a save bar that shows while something is changed. The groups are sub-tabs (LevelEditor). */

/** A section: its title, where its values come from (inherited or customized) with the action on the right, an
 *  optional line on what it covers, then its rows. */
export function SetSection({ id, title, status, intro, children }: {
  id: string; title: string; status?: ReactNode; intro?: ReactNode; children: ReactNode;
}) {
  return (
    <section className="panel set-sec" id={`set-${id}`}>
      <div className="panel-head">{title}{status && <span className="ph-right set-status">{status}</span>}</div>
      {intro && <p className="set-intro">{intro}</p>}
      <div className="set-rows">{children}</div>
    </section>
  );
}

export function Row({ label, hint, children, wide }: { label: string; hint?: ReactNode; children: ReactNode; wide?: boolean }) {
  const id = useId(); // names the controls on the right for who does not see the row
  return (
    <div className={wide ? "set-row wide" : "set-row"} role="group" aria-labelledby={id} aria-describedby={hint ? `${id}-hint` : undefined}>
      <div className="set-label">
        <div className="lbl" id={id}>{label}</div>
        {hint && <div className="desc" id={`${id}-hint`}>{hint}</div>}
      </div>
      <div className="set-ctl">{children}</div>
    </div>
  );
}

export function Toggle({ checked, disabled, onChange, label }: {
  checked: boolean; disabled?: boolean; onChange: (v: boolean) => void; label: string;
}) {
  return (
    <label className="check"><input type="checkbox" checked={checked} disabled={disabled}
      onChange={(e) => onChange(e.target.checked)} /> {label}</label>
  );
}

export function SaveBar({ count, saving, onDiscard }: { count: number; saving: boolean; onDiscard: () => void }) {
  const { t } = useTranslation();
  if (!count) return null;
  return (
    <div className="save-bar" role="status">
      <span>{t("ai.unsaved", { count })}</span>
      <span className="save-bar-actions">
        <button type="button" className="btn" onClick={onDiscard} disabled={saving}>{t("common.cancel")}</button>
        <button type="submit" className="btn primary" disabled={saving}>{t("common.save")}</button>
      </span>
    </div>
  );
}
