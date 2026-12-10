import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import type { InvestigationApi } from "../useInvestigation";

/** The analyst's follow-up request: a new run that starts at the screening with the request and the investigation
 *  so far. Disabled while a run is going on. */
export function FollowUp({ inv, busy }: { inv: InvestigationApi; busy: boolean }) {
  const { t } = useTranslation();
  const [request, setRequest] = useState("");
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (request.trim()) inv.start.mutate(request.trim(), { onSuccess: () => setRequest("") });
  };
  return (
    <>
      <form className="panel follow-up" onSubmit={send}>
        <input className="input" value={request} onChange={(e) => setRequest(e.target.value)} maxLength={4000} disabled={busy}
          placeholder={t("investigation.follow_up_placeholder")} aria-label={t("investigation.follow_up")} />
        <button className="btn" type="submit" disabled={busy || inv.start.isPending || !request.trim()}>
          <Icon name="spark" /> {t("investigation.follow_up_send")}</button>
      </form>
      <ErrorAlert error={inv.start.error} />
    </>
  );
}
