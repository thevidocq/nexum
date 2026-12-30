import { useMutation, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import type { Link, User } from "../api/types";
import { readAgainOnConflict } from "../components/conflict";
import { ConfirmButton } from "../components/ConfirmButton";
import { ErrorAlert, useToast } from "../components/Feedback";
import { LinkBox, Modal } from "../components/Modal";
import { formatDateTime } from "../i18n";

export function StatusTag({ user }: { user: User }) {
  const { t } = useTranslation();
  if (user.locked) return <span className="tag danger">{t("users.locked")}</span>;
  // Colour only for what needs attention: a disabled account. Active and invited are normal states.
  const cls = user.status === "disabled" ? "danger" : "";
  return <span className={`tag ${cls}`}>{t(`users.status_${user.status}`)}</span>;
}

type Action = "reset-mfa" | "reset-link" | "invitation" | "disable" | "enable";

/** What an administrator does on another account: a new link, the second factor, disable or enable. The same for the users of a
 *  tenant (`base`: /users) and, on the platform, for the administrators (/platform/users). `listed`: the list to read again. */
export function UserActions({ user, base, listed, onLink, onDone }: {
  user: User; base: string; listed: QueryKey; onLink: (link: Link) => void; onDone: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const at = `${base}/${user.id}`;
  const action = useMutation({
    mutationFn: async (kind: Action): Promise<Link | null> => {
      if (kind === "disable" || kind === "enable") {
        await api.patch(at, { version: user.version, status: kind === "disable" ? "disabled" : "active" });
        return null;
      }
      if (kind === "reset-mfa") {
        await api.post(`${at}/reset-mfa`);
        return null;
      }
      return api.post<Link>(`${at}/${kind}`);
    },
    onSuccess: (link) => {
      void qc.invalidateQueries({ queryKey: listed });
      toast.success(t("common.saved"));
      if (link) onLink(link); else onDone();
    },
    onError: readAgainOnConflict(qc, [...listed]),
  });
  return <>
    <ErrorAlert error={action.error} />
    <div className="user-actions">
      {user.status === "invited" && <button className="btn small" type="button" disabled={action.isPending} onClick={() => action.mutate("invitation")}>{t("users.new_invite_link")}</button>}
      {user.status === "active" && <button className="btn small" type="button" disabled={action.isPending} onClick={() => action.mutate("reset-link")}>{t("users.reset_link")}</button>}
      {user.mfa_enabled && <ConfirmButton className="btn small" label={t("users.reset_mfa")} disabled={action.isPending}
        onConfirm={() => action.mutate("reset-mfa")} />}
      {/* An invitation is withdrawn by disabling the user: the link stops working. */}
      {(user.status === "active" || user.status === "invited") && <ConfirmButton disabled={action.isPending}
        label={user.status === "invited" ? t("users.withdraw_invitation") : t("users.disable")}
        onConfirm={() => action.mutate("disable")} />}
      {user.status === "disabled" && <button className="btn small" type="button" disabled={action.isPending} onClick={() => action.mutate("enable")}>{t("users.enable")}</button>}
    </div>
  </>;
}

/** An administrator, opened from the platform's lists: who it is and the actions on the account. */
export function AdministratorDialog({ user, listed, onClose }: { user: User; listed: QueryKey; onClose: () => void }) {
  const { t } = useTranslation();
  const [link, setLink] = useState<Link | null>(null);
  return (
    <Modal title={link ? t("users.link_title") : user.display_name} onClose={onClose}
      footer={<button className="btn" type="button" onClick={onClose}>{t("common.close")}</button>}>
      {link ? <LinkBox url={link.url} expiresAt={link.expires_at} /> : <>
        <dl className="props">
          <dt>{t("users.email")}</dt><dd className="mono">{user.email}</dd>
          <dt>{t("common.status")}</dt><dd><StatusTag user={user} /></dd>
          <dt>{t("users.last_login")}</dt><dd className="mono">{formatDateTime(user.last_login_at)}</dd>
        </dl>
        <UserActions user={user} base="/api/v1/platform/users" listed={listed} onLink={setLink} onDone={onClose} />
      </>}
    </Modal>
  );
}
