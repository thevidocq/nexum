import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { ErrorAlert, useToast } from "../components/Feedback";
import { Modal } from "../components/Modal";

interface OrganizationData { id: string; name: string; alarms: number; cases: number }
interface Purged { alarms: number; cases: number }

const SEARCH_FROM = 9; // fewer organizations are read at a glance

/** The tenant's alarms and cases, deleted all together: of the whole tenant or of some organizations. */
export function DataSettings() {
  const { t, i18n } = useTranslation();
  const q = useQuery({ queryKey: ["tenant-data"], queryFn: () => api.get<OrganizationData[]>("/api/v1/settings/data") });
  const [some, setSome] = useState(false);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [find, setFind] = useState("");
  const [alarms, setAlarms] = useState(true);
  const [cases, setCases] = useState(true);
  const [asking, setAsking] = useState(false);

  const all = q.data ?? [];
  const chosen = some ? all.filter((o) => picked.has(o.id)) : all;
  const total = chosen.reduce((sum, o) => ({ alarms: sum.alarms + o.alarms, cases: sum.cases + o.cases }), { alarms: 0, cases: 0 });
  const n = (x: number) => x.toLocaleString(i18n.language);
  const term = find.trim().toLowerCase();
  const nothing = alarms ? total.alarms + total.cases === 0 : !cases || total.cases === 0;
  const toggle = (id: string) => setPicked((was) => { const next = new Set(was); if (!next.delete(id)) next.add(id); return next; });
  const done = () => { setAsking(false); setPicked(new Set()); };

  return (
    <section className="panel" style={{ maxWidth: 720 }}>
      <div className="panel-head">{t("data.title")}</div>
      <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <p className="muted" style={{ margin: 0 }}>{t("data.hint")}</p>
        <ErrorAlert error={q.error} />
        <div className="field" role="radiogroup" aria-label={t("data.where")}><span>{t("data.where")}</span>
          <label className="check"><input type="radio" name="purge-where" checked={!some} onChange={() => setSome(false)} />
            <span>{t("data.all")}</span></label>
          <label className="check"><input type="radio" name="purge-where" checked={some} onChange={() => setSome(true)} />
            <span>{t("data.some")}</span></label>
          {some && <div className="data-orgs">
            {all.length >= SEARCH_FROM && <input className="input" type="search" value={find} onChange={(e) => setFind(e.target.value)}
              placeholder={t("pools.find")} aria-label={t("pools.find")} />}
            <div className="data-orgs-list">
              {all.filter((o) => o.name.toLowerCase().includes(term)).map((o) => (
                <label className="check" key={o.id}><input type="checkbox" checked={picked.has(o.id)} onChange={() => toggle(o.id)} />
                  <span>{o.name}</span>
                  <span className="data-orgs-n muted">{t("data.alarms", { count: o.alarms, n: n(o.alarms) })} · {t("data.cases", { count: o.cases, n: n(o.cases) })}</span></label>))}
            </div>
          </div>}
        </div>
        <div className="field"><span>{t("data.what")}</span>
          <label className="check"><input type="checkbox" checked={alarms} onChange={(e) => setAlarms(e.target.checked)} />
            <span>{t("data.what_alarms")} <span className="mono muted">{n(total.alarms)}</span></span></label>
          <label className="check"><input type="checkbox" checked={alarms || cases} disabled={alarms} onChange={(e) => setCases(e.target.checked)} />
            <span>{t("data.what_cases")} <span className="mono muted">{n(total.cases)}</span></span></label>
          <span className="hint">{t(alarms ? "data.with_alarms" : cases ? "data.only_cases" : "data.choose")}</span></div>
        <div><button type="button" className="btn danger" disabled={!q.data || nothing} onClick={() => setAsking(true)}>{t("data.delete")}</button></div>
      </div>
      {asking && <PurgeDialog alarms={alarms} total={total} organizations={some ? chosen : null} n={n} onDone={done} onClose={() => setAsking(false)} />}
    </section>
  );
}

function PurgeDialog({ alarms, total, organizations, n, onDone, onClose }: {
  alarms: boolean; total: Purged; organizations: OrganizationData[] | null; n: (x: number) => string; onDone: () => void; onClose: () => void;
}) {
  const { t } = useTranslation();
  const { me } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [word, setWord] = useState("");
  const name = me?.tenant_name ?? "";
  const what = (x: Purged) => [...(alarms ? [t("data.alarms", { count: x.alarms, n: n(x.alarms) })] : []), t("data.cases", { count: x.cases, n: n(x.cases) })].join(", ");
  const purge = useMutation({
    mutationFn: () => api.post<Purged>("/api/v1/settings/data/purge", { organization_ids: organizations?.map((o) => o.id) ?? null, alarms }),
    onSuccess: (x) => { void qc.invalidateQueries(); toast.success(t("data.deleted", { what: what(x) })); onDone(); },
  });
  const same = !!name && word.trim().toLowerCase() === name.trim().toLowerCase();
  return (
    <Modal title={t("data.title")} onClose={onClose} footer={<>
      <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
      <button type="submit" form="purge-form" className="btn danger" disabled={!same || purge.isPending}>{t("data.delete")}</button></>}>
      <form id="purge-form" style={{ display: "contents" }} onSubmit={(e) => { e.preventDefault(); if (same) purge.mutate(); }}>
        <ErrorAlert error={purge.error} />
        <p style={{ margin: 0 }}><strong>{what(total)}</strong></p>
        <p style={{ margin: 0 }}>{organizations ? organizations.map((o) => o.name).join(", ") : t("data.all_of", { name })}</p>
        <p className="muted" style={{ margin: 0 }}>{t(alarms ? "data.warning" : "data.warning_cases")}</p>
        <label className="field"><span>{t("data.confirm")} <strong>{name}</strong></span>
          <input className="input" autoComplete="off" value={word} onChange={(e) => setWord(e.target.value)} /></label>
      </form>
    </Modal>
  );
}
