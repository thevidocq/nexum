import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { ErrorAlert } from "../../components/Feedback";
import { Icon } from "../../components/Icon";
import { InvestigationTrace } from "./InvestigationTrace";
import { useInvestigations } from "./useInvestigation";
import { VerdictCard } from "./VerdictCard";

/** The alarm's investigation: the proposed verdict to review, the trace of what the agent did, and a request for a
 *  follow-up. Without an investigation yet: the action that starts one. */
export function InvestigationTab({ alarmId, source, canDecide }: { alarmId: string; source: string; canDecide: boolean }) {
  const { t } = useTranslation();
  const inv = useInvestigations(alarmId);
  const [request, setRequest] = useState("");
  const [focus, setFocus] = useState<{ seq: number; at: number }>();
  const runs = inv.list.data ?? [];
  const latest = runs[0];
  const withVerdict = runs.find((r) => r.result?.verdict);
  const busy = latest && (latest.status === "queued" || latest.status === "running");

  if (inv.list.isLoading) return <div className="muted">{t("common.loading")}</div>;
  if (!latest) {
    return (
      <section className="panel">
        <div className="empty">
          <p style={{ margin: "0 0 12px" }}>{t("investigation.none")}</p>
          <ErrorAlert error={inv.start.error} />
          <button className="btn primary" type="button" disabled={inv.start.isPending} onClick={() => inv.start.mutate(undefined)}>
            <Icon name="spark" /> {t("investigation.start")}</button>
        </div>
      </section>
    );
  }
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (request.trim()) inv.start.mutate(request.trim(), { onSuccess: () => setRequest("") });
  };
  return (
    <div className="investigation">
      {/* The verdict under review is the latest run's; an older one is shown only while a follow-up runs. */}
      {withVerdict && (withVerdict.id === latest.id || busy) && (
        <VerdictCard key={`${withVerdict.id}:${withVerdict.version}`} run={withVerdict} inv={inv} source={source}
          canDecide={canDecide && withVerdict.id === latest.id}
          onStep={(seq) => {
            setFocus({ seq, at: Date.now() });
            document.getElementById(`step-${seq}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
          }} />
      )}
      <InvestigationTrace runs={[...runs].reverse()} inv={inv} source={source} canAct={canDecide} focus={focus} />
      <form className="panel follow-up" onSubmit={send}>
        <input className="input" value={request} onChange={(e) => setRequest(e.target.value)} maxLength={4000} disabled={busy}
          placeholder={t("investigation.follow_up_placeholder")} aria-label={t("investigation.follow_up")} />
        <button className="btn" type="submit" disabled={busy || inv.start.isPending || !request.trim()}>
          <Icon name="spark" /> {t("investigation.follow_up_send")}</button>
      </form>
      <ErrorAlert error={inv.start.error} />
    </div>
  );
}
