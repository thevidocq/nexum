import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import type { Alarm } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ErrorAlert, useToast } from "../../components/Feedback";
import { Modal } from "../../components/Modal";
import { readAgain } from "../../components/readAgain";
import { formatDateTime } from "../../i18n";
import type { CaseDetail, CaseItem } from "../cases/api";
import { useShortCaseName } from "../cases/name";
import { reopensText } from "../cases/reopens";
import { staleCase } from "../cases/staleCase";

/** A case the alarm can enter, and what it already has in common with it. */
type Candidate = CaseItem & { shared: { type: string; value: string }[] };

/** Puts an open alarm into a case of its organization. First the cases that share something with it; a closed one is opened
 *  again, and the dialog says with which alarms. */
export function AddToCaseDialog({ alarm, onClose }: { alarm: Alarm; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const { can } = useAuth();
  const caseName = useShortCaseName();
  const [text, setText] = useState("");
  const q = useSettled(text.trim());
  const [picked, setPicked] = useState<string>();
  const found = useQuery({ queryKey: ["case-candidates", alarm.id, q], placeholderData: keepPreviousData,
    queryFn: () => api.get<{ items: Candidate[]; more: boolean }>(`/api/v1/alarms/${alarm.id}/case-candidates${q ? `?q=${encodeURIComponent(q)}` : ""}`) });
  const chosen = found.data?.items.find((c) => c.id === picked);
  const closed = chosen?.state === "closed";
  // Read with its alarms: what opens again is said before it is done.
  const detail = useQuery({ queryKey: ["case", chosen?.id], enabled: closed, queryFn: () => api.get<CaseDetail>(`/api/v1/cases/${chosen!.id}`) });
  const ref = alarm.external_ref ?? alarm.title;
  const add = useMutation({
    mutationFn: (c: Candidate) => api.post<CaseDetail>(`/api/v1/cases/${c.id}/alarms`, { alarm_id: alarm.id,
      version: closed ? detail.data!.version : c.version, ...(closed && { reopen: true, note: t("cases.add_reopen_note", { ref }) }) }),
    onSuccess: (kase) => {
      qc.setQueryData(["case", kase.id], kase);
      void readAgain(qc);
      toast.success(t("cases.added", { ref, case: kase.ref }));
      navigate(`/cases/${kase.id}`);
    },
    onError: (e) => { staleCase(qc, e); void found.refetch(); },
  });
  return (
    <Modal title={t("cases.add_title")} onClose={onClose} footer={<>
      <button className="btn" type="button" onClick={onClose}>{t("common.cancel")}</button>
      <button className="btn primary" type="button" disabled={!chosen || add.isPending || (closed && !detail.data)}
        onClick={() => chosen && add.mutate(chosen)}>{t(closed ? "cases.add_reopen" : "cases.add_confirm")}</button>
    </>}>
      <ErrorAlert error={add.error ?? found.error ?? detail.error} />
      <p className="muted case-pick-text">{t("cases.add_hint", { ref })}</p>
      <input className="input" value={text} maxLength={200} onChange={(e) => setText(e.target.value)}
        placeholder={t("cases.add_search")} aria-label={t("cases.add_search")} />
      {!found.data ? !found.error && <p className="muted case-pick-text">{t("common.loading")}</p>
        : !found.data.items.length ? <p className="muted case-pick-text">{t(q ? "cases.add_none_found" : "cases.add_none")}</p> : (
          <div className="case-pick" role="radiogroup" aria-label={t("cases.title")}>
            {found.data.items.map((c) => (
              <label key={c.id}>
                <input type="radio" name="case" disabled={c.state === "closed" && !can("alarm.reopen")} checked={c.id === picked} onChange={() => { add.reset(); setPicked(c.id); }} />
                <span className="case-pick-row">
                  <span className="case-pick-name"><span className={`sq ${c.severity}`} role="img" aria-label={t(`severity.${c.severity}`)} />
                    <span className="mono">{c.ref}</span> <span>{caseName(c)}</span>{c.state === "closed" && <i>{t("state.closed")}</i>}</span>
                  <small>{[t("cases.alarms_n", { count: c.alarm_count }), formatDateTime(c.first_event_at ?? c.created_at),
                    ...(c.shared.length ? [t("cases.add_shared", { values: c.shared.slice(0, 3).map((s) => s.value).join(", ") })] : [])].join(" · ")}</small>
                </span>
              </label>
            ))}
          </div>
        )}
      {found.data?.more && <p className="hint case-pick-text">{t("cases.add_more")}</p>}
      {closed && detail.data && <p className="hint case-pick-text">{reopensText(detail.data, t)}</p>}
    </Modal>
  );
}

/** The text once the typing stops: a search at each letter would ask the server for nothing. */
function useSettled(value: string): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), 250);
    return () => clearTimeout(timer);
  }, [value]);
  return settled;
}
