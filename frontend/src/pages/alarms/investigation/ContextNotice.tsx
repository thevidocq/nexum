import { useTranslation } from "react-i18next";
import { Icon } from "../../../components/Icon";
import { formatNumber } from "../../../i18n";
import { contextOf, stepRanges } from "./context";

/** The context-window warning: short in the verdict band, complete above the screening. */
export function ContextNotice({ result, full }: { result: unknown; full?: boolean }) {
  const { t } = useTranslation();
  const c = contextOf(result);
  if (!c) return null;
  const window = formatNumber(c.window);
  const lines: string[] = [];
  if (c.shortened.length) {
    const steps = stepRanges(c.shortened);
    lines.push(full ? t("investigation.context_shortened_full", { window, steps, count: c.shortened.length })
      : t("investigation.context_shortened", { window, steps, count: c.shortened.length }));
  }
  if (c.cut) lines.push(t("investigation.context_cut", { window }));
  return (
    <div className={full ? "ctx-warn inv-ctx" : "ctx-warn"} role="note">
      <Icon name="alert-triangle" size={14} />
      <div>{lines.map((l) => <p key={l}>{l}</p>)}</div>
    </div>
  );
}
