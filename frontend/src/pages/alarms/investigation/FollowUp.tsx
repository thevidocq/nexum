import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { ErrorAlert } from "../../../components/Feedback";
import { Icon } from "../../../components/Icon";
import { isAsked, type InvestigationApi } from "../useInvestigation";

/** The analyst's follow-up request ("Ask the agent"), a panel like the phases above it: a new run that starts at the screening with the request and the investigation
 *  so far. Disabled while a run is going on. */
export function FollowUp({ inv, busy }: { inv: InvestigationApi; busy: boolean }) {
  const { t } = useTranslation();
  const [request, setRequest] = useState("");
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (request.trim()) inv.start.mutate({ ask: request.trim() }, { onSuccess: () => setRequest("") });
  };
  return (
    <>
      <form className="panel inv-sec follow-up" onSubmit={send}>
        <h3 className="inv-h"><span className="inv-h-l"><b className="inv-phase">{t("investigation.follow_up")}</b></span></h3>
        <div className="follow-up-row">
          <input className="input" value={request} onChange={(e) => setRequest(e.target.value)} maxLength={4000}
            disabled={busy} placeholder={t("investigation.follow_up_placeholder")} aria-label={t("investigation.follow_up")} />
          <button className="btn" type="submit" disabled={busy || inv.start.isPending || !request.trim()}>
            <Icon name="spark" /> {t("investigation.follow_up_send")}</button>
        </div>
      </form>
      <ErrorAlert error={isAsked(inv.start.variables) ? inv.start.error : null} />
    </>
  );
}
