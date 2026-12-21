import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

/** A destructive action in two clicks: the first asks to confirm (the label changes), the second does it. Leaving
 *  the button (blur) cancels. */
export function ConfirmButton({ label, onConfirm, className = "btn small danger", disabled, style }: {
  label: ReactNode; onConfirm: () => void; className?: string; disabled?: boolean; style?: React.CSSProperties;
}) {
  const { t } = useTranslation();
  const [armed, setArmed] = useState(false);
  return (
    <button type="button" className={className} disabled={disabled} style={style} onBlur={() => setArmed(false)}
      onClick={() => { if (armed) { setArmed(false); onConfirm(); } else setArmed(true); }}>
      {armed ? <>{t("common.confirm")}: {label}</> : label}
    </button>
  );
}
