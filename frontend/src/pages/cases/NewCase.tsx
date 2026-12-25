import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api } from "../../api/client";
import type { AlarmListItem, AlarmPage, Connector, Organization, Severity } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { newKey, SEVERITIES, SeverityLabel, StateTag } from "../../components/AlarmBits";
import { ErrorAlert, useErrorText, useToast } from "../../components/Feedback";
import { MultiFilter, SelectFilter } from "../../components/FilterMenu";
import { ListFooter } from "../../components/ListParts";
import { TimeRangePicker } from "../../components/TimeRangePicker";
import { bounds } from "../../components/timeRange";
import { formatDateTime, formatRelative } from "../../i18n";
import { PageHead } from "../../layouts/Shell";

const STEPS = ["data", "alarms", "review"] as const;
type Step = (typeof STEPS)[number];
const MIN_ALARMS = 2;  // the server's own limits: a case left with one alarm is dissolved
const MAX_ALARMS = 100;
interface Data { organization: string; name: string; owner: string; note: string }

/** A case an analyst builds by hand, in three steps: its data, its alarms, the review. Its alarms are of one
 *  organization and in no other case, as for every case. */
export function NewCase() {
  const { t } = useTranslation();
  const { me, can } = useAuth();
  const [step, setStep] = useState<Step>("data");
  const [data, setData] = useState<Data>({ organization: "", name: "", owner: "me", note: "" });
  const [picked, setPicked] = useState<AlarmListItem[]>([]);
  const [lead, setLead] = useState("");
  const [investigate, setInvestigate] = useState(true);
  const at = STEPS.indexOf(step);
  const reachable = (s: Step) => s === "data" || (!!data.organization && (s === "alarms" || picked.length >= MIN_ALARMS));
  const next = STEPS[at + 1];
  const change = (patch: Partial<Data>) => {
    if (patch.organization !== undefined && patch.organization !== data.organization) setPicked([]);  // of the other one
    setData({ ...data, ...patch });
  };
  const toggle = (a: AlarmListItem) => setPicked((was) => (was.some((x) => x.id === a.id) ? was.filter((x) => x.id !== a.id)
    : was.length < MAX_ALARMS ? [...was, a] : was));
  const leading = picked.some((a) => a.id === lead) ? lead : first(picked);  // the chosen one, unless it was removed
  const create = useCreate();
  const save = () => create.mutate({ alarm_ids: picked.map((a) => a.id), lead_alarm_id: leading, name: data.name.trim(), note: data.note.trim(),
    owner_id: data.owner === "me" ? me!.id : data.owner || null, investigate: investigate && can("ai.use") });
  return (
    <>
      <PageHead crumb={<Link to="/cases">{t("cases.title")}</Link>} title={t("cases.wizard.title")} />
      <section className="panel" style={{ overflow: "visible" }}>
        <ol className="wizard-steps">
          {STEPS.map((s, i) => (
            <li key={s}><button type="button" aria-current={s === step ? "step" : undefined} disabled={!reachable(s)} onClick={() => setStep(s)}>
              <span className="mono">{i + 1}</span>{t(`cases.wizard.step_${s}`)}</button></li>))}
        </ol>
        {step === "data" && <DataStep data={data} onChange={change} />}
        {step === "alarms" && <AlarmsStep organization={data.organization} picked={picked} onToggle={toggle} onClear={() => setPicked([])} />}
        {step === "review" && <ReviewStep data={data} picked={picked} lead={leading} onLead={setLead} onRemove={toggle}
          investigate={investigate} onInvestigate={setInvestigate} />}
        {step === "review" && create.error && <div className="wizard-error"><ErrorAlert error={create.error} /></div>}
        <div className="wizard-foot">
          <Link className="btn" to="/cases">{t("common.cancel")}</Link>
          {at > 0 && picked.length < MIN_ALARMS && <span className="hint muted">{t("cases.wizard.at_least_two")}</span>}
          {at > 0 && <button type="button" className="btn" style={{ marginLeft: "auto" }} onClick={() => setStep(STEPS[at - 1])}>{t("common.back")}</button>}
          {next ? <button type="button" className="btn primary" style={at ? undefined : { marginLeft: "auto" }} disabled={!reachable(next)} onClick={() => setStep(next)}>{t("cases.wizard.next")}</button>
            : <button type="button" className="btn primary" disabled={picked.length < MIN_ALARMS || create.isPending} onClick={save}>{t("cases.wizard.create")}</button>}
        </div>
      </section>
    </>
  );
}

interface NewCaseBody { alarm_ids: string[]; lead_alarm_id: string; name: string; note: string; owner_id: string | null; investigate: boolean }

/** Creates the case and opens it. The same content sent again (a lost answer) gives back the case already created. */
function useCreate() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const errorText = useErrorText();
  const sent = useRef({ content: "", key: "" });
  return useMutation({
    mutationFn: (body: NewCaseBody) => {
      const content = JSON.stringify(body);
      if (sent.current.content !== content) sent.current = { content, key: newKey() };
      return api.create<{ id: string; ref: string; investigation_refused: string | null }>("/api/v1/cases", body, sent.current.key);
    },
    onSuccess: (made) => {
      void qc.invalidateQueries({ queryKey: ["cases"] });
      const refused = made.investigation_refused;
      if (refused) toast.failure(t("cases.wizard.created_no_investigation", { ref: made.ref, reason: errorText(new ApiError(422, refused, refused, null)) }));
      else toast.success(t("cases.wizard.created", { ref: made.ref }));
      navigate(`/cases/${made.id}`, { replace: true });
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: ["alarms"] }),  // refused too: an alarm may be in a case since
  });
}

const when = (a: AlarmListItem) => a.source_created_at ?? a.created_at;
const first = (alarms: AlarmListItem[]) => [...alarms].sort((a, b) => when(a).localeCompare(when(b)))[0]?.id ?? "";

function useOrganizations() {
  return useQuery({ queryKey: ["organizations"], queryFn: () => api.get<Organization[]>("/api/v1/organizations") });
}

function useAssignable(organization: string) {
  const { can } = useAuth();
  return useQuery({ queryKey: ["assignable", organization], enabled: can("alarm.assign_any") && !!organization,
    queryFn: () => api.get<{ id: string; display_name: string }[]>(`/api/v1/alarms/assignable?organization_id=${organization}`) });
}

function DataStep({ data, onChange }: { data: Data; onChange: (p: Partial<Data>) => void }) {
  const { t } = useTranslation();
  const { me } = useAuth();
  const organizations = useOrganizations();
  const people = useAssignable(data.organization);
  return (
    <div className="wizard-form">
      <label className="field"><span>{t("alarm.organization")}</span>
        <select className="input" value={data.organization} onChange={(e) => onChange({ organization: e.target.value, owner: "me" })}>
          <option value="">{t("cases.wizard.choose_organization")}</option>
          {organizations.data?.filter((o) => o.active).map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        </select>
        <span className="hint">{t("cases.wizard.organization_hint")}</span></label>
      <label className="field"><span>{t("cases.col_case")}</span>
        <input className="input" value={data.name} maxLength={200} onChange={(e) => onChange({ name: e.target.value })} placeholder={t("cases.wizard.name_auto")} />
        <span className="hint">{t("cases.wizard.name_hint")}</span></label>
      <label className="field"><span>{t("alarm.owner")}</span>
        <select className="input" value={data.owner} onChange={(e) => onChange({ owner: e.target.value })}>
          <option value="me">{me?.display_name}</option>
          <option value="">{t("cases.wizard.owner_keep")}</option>
          {people.data?.filter((u) => u.id !== me?.id).map((u) => <option key={u.id} value={u.id}>{u.display_name}</option>)}
        </select></label>
      <label className="field"><span>{t("cases.wizard.note")}</span>
        <textarea className="input" rows={4} value={data.note} maxLength={4000} onChange={(e) => onChange({ note: e.target.value })} />
        <span className="hint">{t("cases.wizard.note_hint")}</span></label>
    </div>
  );
}

function AlarmsStep({ organization, picked, onToggle, onClear }: {
  organization: string; picked: AlarmListItem[]; onToggle: (a: AlarmListItem) => void; onClear: () => void;
}) {
  const { t } = useTranslation();
  const { can } = useAuth();
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [severity, setSeverity] = useState<Severity[]>([]);
  const [connector, setConnector] = useState("");
  const [time, setTime] = useState("");
  const connectors = useQuery({ queryKey: ["connectors"], queryFn: () => api.get<Connector[]>("/api/v1/connectors"), enabled: can("connector.read") });
  const sources = connectors.data?.filter((c) => c.organization.id === organization) ?? [];
  const list = useInfiniteQuery({ queryKey: ["alarms", "new-case", organization, q, severity.join(","), connector, time], initialPageParam: "",
    queryFn: ({ pageParam }) => {
      const p = new URLSearchParams({ view: "open", organization_id: organization });
      if (q) p.set("q", q);
      severity.forEach((s) => p.append("severity", s));
      if (connector) p.set("connector_id", connector);
      const b = bounds(time);
      if (b.from) p.set("from", b.from);
      if (b.to) p.set("to", b.to);
      if (pageParam) p.set("cursor", pageParam);
      return api.get<AlarmPage>(`/api/v1/alarms?${p}`);
    },
    getNextPageParam: (last) => last.next_cursor ?? undefined });
  const rows = list.data?.pages.flatMap((p) => p.items) ?? [];
  const has = (id: string) => picked.some((a) => a.id === id);
  return (
    <>
      <div className="toolbar has-search">
        <MultiFilter<Severity> label={t("alarm.severity")} values={severity} onChange={setSeverity} allLabel={t("alarms.all_severities")} onlyLabel={t("alarms.only_this")}
          options={SEVERITIES.map((s) => ({ value: s, label: <SeverityLabel severity={s} />, short: t(`severity.${s}`) }))} />
        {sources.length > 1 && <SelectFilter label={t("alarm.source")} value={connector} active={!!connector} onChange={setConnector}
          options={[{ value: "", label: t("alarms.all_sources"), short: t("alarms.all_f") }, ...sources.map((c) => ({ value: c.id, label: c.name }))]} />}
        <span className="muted" style={{ marginLeft: "auto", fontSize: 12 }}>{t("cases.wizard.selected", { count: picked.length })}
          {picked.length > 0 && <> · <button type="button" className="link-btn" onClick={onClear}>{t("cases.wizard.clear")}</button></>}</span>
      </div>
      <div className="toolbar-search">
        <form onSubmit={(e) => { e.preventDefault(); setQ(search.trim()); }}>
          <input className="input" type="search" value={search} placeholder={t("alarms.search")} aria-label={t("alarms.search")}
            onChange={(e) => { setSearch(e.target.value); if (!e.target.value) setQ(""); }} />
        </form>
        <TimeRangePicker value={time} onChange={setTime} />
      </div>
      {list.error && <div className="wizard-error"><ErrorAlert error={list.error} /></div>}
      <div className="table-wrap wizard-alarms">
        <table className="tbl queue">
          <colgroup><col className="c-select" /><col className="c-sev" /><col className="c-id" /><col /><col className="c-case" /><col className="c-state" /><col className="c-owner" /><col className="c-age" /></colgroup>
          <thead><tr><th className="select-cell" /><th>{t("alarm.severity")}</th><th>{t("alarms.col_id")}</th><th>{t("alarms.col_alarm")}</th>
            <th>{t("investigation.kv_case")}</th><th>{t("alarm.state")}</th><th>{t("alarm.owner")}</th><th>{t("alarm.age")}</th></tr></thead>
          <tbody>
            {rows.map((a) => (
              <tr key={a.id} className={`sev-row ${a.severity} ${a.case ? "taken" : "clickable"}`} aria-selected={has(a.id)} title={a.case ? t("cases.wizard.in_case", { ref: a.case.ref }) : undefined}
                onClick={() => !a.case && onToggle(a)}>
                <td className="select-cell" onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={has(a.id)} disabled={!!a.case} onChange={() => onToggle(a)}
                  aria-label={t("alarms.select_alarm", { ref: a.external_ref ?? a.title })} /></td>
                <AlarmCells a={a} />
                <td>{a.case ? <span className="mono">{a.case.ref}</span> : <span className="muted">—</span>}</td>
                <td><StateTag state={a.state} /></td>
                <td className={a.owner ? "" : "unassigned"}>{a.owner?.name ?? t("alarm.unassigned")}</td>
                <td className="mono muted" title={formatDateTime(when(a))}>{formatRelative(when(a))}</td>
              </tr>))}
          </tbody>
        </table>
        {!list.isPending && rows.length === 0 && <div className="empty">{t("cases.wizard.no_alarms")}</div>}
      </div>
      <ListFooter shown={rows.length} total={list.data?.pages[0].total ?? 0} loading={list.isFetchingNextPage} onMore={list.hasNextPage ? () => void list.fetchNextPage() : undefined} />
    </>
  );
}

/** Severity, reference, title and source of an alarm, as in the queue. */
function AlarmCells({ a }: { a: AlarmListItem }) {
  return (
    <>
      <td className="sev-cell"><SeverityLabel severity={a.severity} /></td>
      <td className="mono">{a.external_ref ?? "—"}</td>
      <td className="alarm-cell"><span className="alarm-title">{a.title}</span><div className="alarm-sub">{a.connector.name}</div></td>
    </>
  );
}

function ReviewStep({ data, picked, lead, onLead, onRemove, investigate, onInvestigate }: {
  data: Data; picked: AlarmListItem[]; lead: string; onLead: (id: string) => void; onRemove: (a: AlarmListItem) => void; investigate: boolean; onInvestigate: (v: boolean) => void;
}) {
  const { t } = useTranslation();
  const { me, can } = useAuth();
  const organizations = useOrganizations();
  const people = useAssignable(data.organization);
  const highest = SEVERITIES.find((s) => picked.some((a) => a.severity === s));
  const rows = [...picked].sort((a, b) => when(a).localeCompare(when(b)));
  const facts: [string, React.ReactNode][] = [
    [t("cases.col_case"), data.name.trim() || <span className="muted">{t("cases.wizard.name_auto")}</span>],
    [t("alarm.organization"), organizations.data?.find((o) => o.id === data.organization)?.name],
    [t("alarm.severity"), highest && <SeverityLabel severity={highest} />],
    [t("alarm.owner"), data.owner === "me" ? me?.display_name : people.data?.find((u) => u.id === data.owner)?.display_name ?? t("cases.wizard.owner_keep")],
    ...(data.note.trim() ? [[t("cases.wizard.note"), data.note.trim()] as [string, React.ReactNode]] : [])];
  return (
    <>
      <div className="pgroup"><div className="kv-rows">
        {facts.map(([k, v]) => <div key={k} className="kv-row"><span className="k">{k}</span><span className="v">{v}</span></div>)}
      </div></div>
      <div className="pgroup">
        <h3 className="pgroup-h">{t("cases.alarms_title")}<span>{t("cases.alarms_n", { count: picked.length })}</span></h3>
        <p className="hint muted" style={{ margin: "0 0 8px", fontSize: 12 }}>{t("cases.wizard.lead_hint")}</p>
      </div>
      <div className="table-wrap">
        <table className="tbl queue">
          <colgroup><col style={{ width: 84 }} /><col className="c-sev" /><col className="c-id" /><col /><col className="c-age" /><col style={{ width: 70 }} /></colgroup>
          <thead><tr><th>{t("cases.lead")}</th><th>{t("alarm.severity")}</th><th>{t("alarms.col_id")}</th><th>{t("alarms.col_alarm")}</th><th>{t("alarm.age")}</th><th /></tr></thead>
          <tbody>
            {rows.map((a) => (
              <tr key={a.id} className={`sev-row ${a.severity}`}>
                <td><input type="radio" name="lead" checked={a.id === lead} onChange={() => onLead(a.id)} aria-label={`${t("cases.lead")}: ${a.external_ref ?? a.title}`} /></td>
                <AlarmCells a={a} />
                <td className="mono muted" title={formatDateTime(when(a))}>{formatRelative(when(a))}</td>
                <td><button type="button" className="link-btn" onClick={() => onRemove(a)}>{t("cases.detach")}</button></td>
              </tr>))}
          </tbody>
        </table>
      </div>
      {can("ai.use") && <label className="wizard-check"><input type="checkbox" checked={investigate} onChange={(e) => onInvestigate(e.target.checked)} /> {t("cases.wizard.investigate")}</label>}
    </>
  );
}
