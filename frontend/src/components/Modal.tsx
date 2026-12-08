import { useEffect, useRef, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { formatDateTime } from "../i18n";
import { copyText } from "./clipboard";
import { useToast } from "./Feedback";
import { Icon } from "./Icon";

export function Modal({ title, onClose, children, footer }: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const { t } = useTranslation();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.querySelector<HTMLElement>("input, select, textarea, button")?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    ref.current?.addEventListener("keydown", onKey);
    const node = ref.current;
    return () => {
      node?.removeEventListener("keydown", onKey);
      prev?.focus();
    };
  }, [onClose]);
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} ref={ref}>
        <div className="modal-head">
          {title}
          <button type="button" className="btn ghost small" style={{ marginLeft: "auto" }} aria-label={t("common.close")} onClick={onClose}>
            <Icon name="x" />
          </button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

/** A one-time link to hand over (invitation, password reset), with copy button. */
export function LinkBox({ url, expiresAt }: { url: string; expiresAt: string }) {
  const { t } = useTranslation();
  const toast = useToast();
  return (
    <div className="field">
      <span>{t("common.one_time_link")}</span>
      <div style={{ display: "flex", gap: 8 }}>
        <input className="input mono" readOnly value={url} onFocus={(e) => e.currentTarget.select()} aria-label={t("common.one_time_link")} />
        <button type="button" className="btn" onClick={() => void copyText(url).then((ok) => (ok ? toast.success(t("common.copied")) : toast.failure(t("common.copy_failed"))))}>
          <Icon name="copy" /> {t("common.copy")}
        </button>
      </div>
      <span className="hint">{t("common.link_expires", { date: formatDateTime(expiresAt) })}</span>
    </div>
  );
}
