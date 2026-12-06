import { useTranslation } from "react-i18next";
import { THEMES, type Theme } from "../theme";

/** Three swatches drawn with each theme's own colours (data-theme on the swatch). */
export function ThemePicker({ value, onChange, disabled }: { value: Theme; onChange: (t: Theme) => void; disabled?: boolean }) {
  const { t } = useTranslation();
  return (
    <div className="theme-picker" role="radiogroup" aria-label={t("theme.label")}>
      {THEMES.map((th) => (
        <label key={th} className={`theme-option${value === th ? " selected" : ""}`}>
          <input type="radio" name="theme" className="visually-hidden" value={th} checked={value === th}
            disabled={disabled} onChange={() => onChange(th)} />
          <span className="theme-swatch" data-theme={th} aria-hidden="true">
            <span className="sw-nav" /><span className="sw-main"><span className="sw-line" /><span className="sw-line short" /><span className="sw-accent" /></span>
          </span>
          <span>{t(`theme.${th}`)}</span>
        </label>
      ))}
    </div>
  );
}
