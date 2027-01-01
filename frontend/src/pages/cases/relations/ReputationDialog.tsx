import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../../../api/client";
import { ErrorAlert } from "../../../components/Feedback";
import { Modal } from "../../../components/Modal";
import { formatDateTime } from "../../../i18n";
import type { LookupRecord } from "../../integrations/api";
import { RecordList } from "../../integrations/RecordList";
import type { CaseDetail } from "../api";
import type { GraphNode } from "./graph";
import { AlarmsOf } from "./Preview";

interface Reputation {
  answers: { integration: string; product: string | null; records: LookupRecord[]; error: string | null; at: string }[];
  /** A threat intelligence integration of the organization takes this value. */
  can_ask: boolean;
}

/** The reputation of an indicator: what the investigations found, read at no cost; *Update* asks the services again. */
export function ReputationDialog({ kase, node, onClose }: { kase: CaseDetail; node: GraphNode; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const at = `/api/v1/cases/${kase.id}/reputation`;
  const key = ["reputation", kase.id, node.value];
  const q = useQuery({ queryKey: key, staleTime: Infinity, queryFn: () => api.get<Reputation>(`${at}?value=${encodeURIComponent(node.value!)}`) });
  const ask = useMutation({ mutationFn: () => api.post<Reputation>(at, { value: node.value }), onSuccess: (r) => qc.setQueryData(key, r) });
  const answers = q.data?.answers ?? [];
  return (
    <Modal title={node.value!} onClose={onClose} footer={<>
      {q.data?.can_ask && <button type="button" className="btn" disabled={ask.isPending} onClick={() => ask.mutate()}>
        {t(ask.isPending ? "relations.asking" : answers.length ? "relations.update" : "relations.ask")}</button>}
      <button type="button" className="btn primary" onClick={onClose}>{t("common.close")}</button></>}>
      <div className="relations-reputation">
        <div className="muted">{t(`entity.${node.type}`, { defaultValue: node.type })}</div>
        <h3 className="pgroup-h">{t("relations.reputation")}</h3>
        <ErrorAlert error={q.error ?? ask.error} />
        {q.isLoading && <p className="muted">{t("common.loading")}</p>}
        {q.data && answers.length === 0 && <p className="muted">{t(q.data.can_ask ? "relations.not_asked" : "relations.no_service")}</p>}
        {answers.map((a) => (
          <section key={a.integration}>
            <div className="hint">{t("relations.source", { product: a.product ?? a.integration, when: formatDateTime(a.at) })}</div>
            {a.error ? <p className="danger-text">{a.error}</p> : a.records.length ? <RecordList records={a.records} /> : <p>{t("relations.unknown")}</p>}
          </section>
        ))}
        <h3 className="pgroup-h">{t("relations.alarms")}</h3>
        <AlarmsOf kase={kase} node={node} />
      </div>
    </Modal>
  );
}
