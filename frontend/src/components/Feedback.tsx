import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../api/client";

/** Translated text for an API error: the code's translation, else the server's English message. */
export function useErrorText() {
  const { t, i18n } = useTranslation();
  return (err: unknown): string => {
    if (err instanceof ApiError) {
      const key = `errors.${err.code}`;
      return i18n.exists(key) ? t(key, { ...err.details }) : err.message; // its details name what is wrong
    }
    return t("errors.unexpected");
  };
}

/** `where`: names the place an error points to from its details (a form's section and field), when the page knows
 *  its labels. */
export function ErrorAlert({ error, where }: { error: unknown; where?: (details: Record<string, unknown>) => string | null }) {
  const { t } = useTranslation();
  const text = useErrorText();
  if (!error) return null;
  const rid = error instanceof ApiError ? error.requestId : null;
  const place = error instanceof ApiError && where ? where(error.details ?? {}) : null;
  return (
    <div className="alert error" role="alert">
      <div>
        <div>{text(error)}</div>
        {place && <div>{t("common.error_where", { place })}</div>}
        {rid && <div className="code">{t("common.error_code", { code: rid.slice(0, 12) })}</div>}
      </div>
    </div>
  );
}

interface Toast {
  id: number;
  kind: "success" | "error" | "info";
  text: string;
  code?: string | null;
}

const ToastCtx = createContext<{ notify: (t: Omit<Toast, "id">) => void } | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const { t } = useTranslation();
  const notify = useCallback((toast: Omit<Toast, "id">) => {
    const id = Date.now() + Math.random();
    setToasts((all) => [...all, { ...toast, id }]);
    setTimeout(() => setToasts((all) => all.filter((x) => x.id !== id)), toast.kind === "error" ? 8000 : 4000);
  }, []);
  return (
    <ToastCtx.Provider value={{ notify }}>
      {children}
      <div className="toast-stack" aria-live="polite">
        {toasts.map((x) => (
          <div key={x.id} className={`alert ${x.kind}`}>
            <div>
              <div>{x.text}</div>
              {x.code && <div className="code">{t("common.error_code", { code: x.code.slice(0, 12) })}</div>}
            </div>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export function useToast() {
  const v = useContext(ToastCtx);
  const text = useErrorText();
  if (!v) throw new Error("useToast outside ToastProvider");
  return {
    success: (msg: string) => v.notify({ kind: "success", text: msg }),
    error: (err: unknown) => v.notify({ kind: "error", text: text(err), code: err instanceof ApiError ? err.requestId : null }),
    /** A failure that is not an API error, with its translated text. */
    failure: (msg: string) => v.notify({ kind: "error", text: msg }),
  };
}
