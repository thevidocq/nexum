import { useTranslation } from "react-i18next";
import { PageHead } from "../../layouts/Shell";
import { InterfacePanel } from "./InterfacePanel";
import { ProfilePanel } from "./ProfilePanel";
import { SecurityPanel } from "./SecurityPanel";
import { SessionsPanel } from "./SessionsPanel";

/** The user's own account: profile, interface, security, sessions, one column of setting rows. */
export function Account() {
  const { t } = useTranslation();
  return (
    <div className="account-page">
      <PageHead crumb={t("nav.personal")} title={t("account.title")} />
      <ProfilePanel />
      <InterfacePanel />
      <SecurityPanel />
      <SessionsPanel />
    </div>
  );
}
