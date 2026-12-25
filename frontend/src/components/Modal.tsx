import { useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { formatDateTime } from "../i18n";
import { copyText } from "./clipboard";
import { useToast } from "./Feedback";
import { Icon } from "./Icon";

/** The dialogs open now, the one in front last: only that one answers the keyboard. */
const opened: HTMLElement[] = [];
const FOCUSABLE = "a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled)";

/** Tab goes round inside the dialog, never to the page behind it. */
function keepInside(dialog: HTMLElement, e: KeyboardEvent) {
  const all = [...dialog.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((x) => x.tabIndex >= 0 && (x.checkVisibility?.() ?? true));
  const at = document.activeElement;
  const edge = e.shiftKey ? all[0] : all[all.length - 1];
  if (!edge || (at !== edge && dialog.contains(at))) return;
  e.preventDefault();
  (e.shiftKey ? all[all.length - 1] : all[0]).focus();
}

/** A dialog, placed at the end of the page and not where it is opened: a dialog's form inside another form (a settings
 *  page) is never submitted by the script (browsers stop its event at the outer form) and the browser reloads the page
 *  instead of saving. React still passes the event up its own tree: it stops here, or the outer form would save too. */
export function Modal({ title, onClose, children, footer }: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const { t } = useTranslation();
  const ref = useRef<HTMLDivElement>(null);
  // Read when needed: a new onClose at every render of the page must not run the focus logic again.
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    // The first field, else the first button of the dialog's content; the close button only when there is nothing else.
    const dialog = ref.current;
    const first = dialog?.querySelector<HTMLElement>(".modal-body :is(input, select, textarea)")
      ?? dialog?.querySelector<HTMLElement>(":is(.modal-body, .modal-foot) button") ?? dialog?.querySelector<HTMLElement>("button");
    first?.focus();
    // On the page, not on the dialog: a click on its text, or a button disabled while it saves, takes the focus out.
    const onKey = (e: KeyboardEvent) => {
      if (!dialog || opened[opened.length - 1] !== dialog) return;
      if (e.key === "Escape") close.current();
      else if (e.key === "Tab") keepInside(dialog, e);
    };
    if (dialog) opened.push(dialog);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      if (dialog) opened.splice(opened.indexOf(dialog), 1);
      prev?.focus();
    };
  }, []);
  return createPortal(
    // The second press of a double click never closes: the button pressed has just opened this dialog, or put a one-time
    // link in place of the form.
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && e.detail < 2 && onClose()}
      onSubmit={(e) => e.stopPropagation()}>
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
    </div>,
    document.body,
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
