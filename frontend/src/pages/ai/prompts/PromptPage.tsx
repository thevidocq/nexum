import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { ApiError, api } from "../../../api/client";
import { useAuth } from "../../../auth/AuthContext";
import { ConfirmButton } from "../../../components/ConfirmButton";
import { ErrorAlert, useToast } from "../../../components/Feedback";
import { Modal } from "../../../components/Modal";
import { SetSection } from "../SettingsLayout";
import { PromptVersions } from "./PromptVersions";
import { promptName, type PromptDetail } from "./types";

// Texts being written, by user, endpoint and prompt: kept while the user looks at another page of the app, never shown
// to who signs in after them in the same tab.
const drafts = new Map<string, string>();

/** One prompt: its text (editable, with the variables and the fixed security rules) and its versions. */
export function PromptPage({ endpoint, name, onBack }: { endpoint: string; name: string; onBack: () => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const qc = useQueryClient();
  const url = `${endpoint}/${name}`;
  const mine = `${useAuth().me?.id}:${url}`;
  const key = ["prompts", endpoint, name];
  const [params, setParams] = useSearchParams();
  const tab = params.has("versions") ? "versions" : "text";
  const go = (x: string) => setParams((p) => {
    const n = new URLSearchParams(p);
    if (x === "versions") n.set("versions", ""); else n.delete("versions");
    return n;
  }, { replace: true });
  const q = useQuery({ queryKey: key, queryFn: () => api.get<PromptDetail>(url) });
  const p = q.data;
  const [draft, setDraftState] = useState<string | null>(() => drafts.get(mine) ?? null);
  const setDraft = (x: string | null) => { if (x === null) drafts.delete(mine); else drafts.set(mine, x); setDraftState(x); };
  const [note, setNote] = useState("");
  const [preview, setPreview] = useState<string | null>(null);

  const done = (d: PromptDetail) => {
    qc.setQueryData(key, d);
    void qc.invalidateQueries({ queryKey: ["prompts", endpoint], exact: true });
    setDraft(null);
    setNote("");
  };
  // Changed by someone else meanwhile: read again (the text being written stays).
  const stale = (e: Error) => { if (e instanceof ApiError && e.status === 409) void q.refetch(); };
  const save = useMutation({
    mutationFn: () => api.post<PromptDetail>(`${url}/versions`, { text: draft, note: note.trim() || null, revision: p!.revision }),
    onSuccess: (d) => { done(d); toast.success(t("prompts.saved", { n: d.active })); },
    onError: stale,
  });
  const activate = useMutation({
    mutationFn: (number: number | null) => api.post<PromptDetail>(`${url}/activate`, { number, revision: p!.revision }),
    onSuccess: (d) => { done(d); toast.success(t("prompts.restored")); },
    onError: stale,
  });
  const see = useMutation({
    mutationFn: () => api.post<{ text: string }>(`${url}/preview`, { text: draft ?? p!.text }),
    onSuccess: (r) => setPreview(r.text),
  });

  const back = <button type="button" className="link-btn prompts-back" onClick={onBack}>← {t("prompts.all")}</button>;
  if (!p) return <div className="prompts-main">{back}<ErrorAlert error={q.error} /></div>;
  const changed = draft !== null && draft.trim() !== p.text;
  const next = Math.max(0, ...p.versions.map((v) => v.number)) + 1;
  const base = p.base.level === "platform" ? t("prompts.platform_v", { n: p.base.version }) : t("prompts.original");
  const about = p.group === "investigation" ? p.key : p.group;
  return (
    <div className="prompts-main">
      {back}
      <SetSection id="prompt" title={promptName(t, p.key)} intro={t(`prompts.about_${about}`)}
        status={<><span>{p.active ? t("prompts.customized_v", { n: p.active }) : base}</span>
          {p.active !== null && <ConfirmButton className="link-btn" disabled={activate.isPending} onConfirm={() => activate.mutate(null)}
            label={t(p.base.level === "platform" ? "prompts.restore_platform" : "prompts.restore_original")} />}</>}>
        <div className="prompts-body">
          <div className="tabs" role="tablist">
            <button type="button" role="tab" aria-selected={tab === "text"} onClick={() => go("text")}>{t("prompts.tab_text")}</button>
            <button type="button" role="tab" aria-selected={tab === "versions"} onClick={() => go("versions")}>
              {t("prompts.tab_versions")} <span className="filter-count prompts-n">{p.versions.length}</span></button>
          </div>
          {p.base_changed && <div className="alert info"><div>{t(p.base.level === "platform" ? "prompts.base_changed_platform" : "prompts.base_changed_release", { release: p.release })}</div></div>}
          <ErrorAlert error={save.error ?? activate.error ?? see.error} />
          {tab === "text" ? <>
            <textarea className="input prompts-text" value={draft ?? p.text} onChange={(e) => setDraft(e.target.value)}
              aria-label={t("prompts.tab_text")} spellCheck={false} />
            {(p.variables.length > 0 || p.conditions.length > 0) && (
              <div className="prompts-vars">
                {p.variables.length > 0 && <div><span>{t("prompts.variables")}</span>{p.variables.map((x) => <code key={x}>{`{${x}}`}</code>)}</div>}
                {p.conditions.map((x) => <div key={x}><code>{`[[if ${x}]] … [[end]]`}</code><span>{t(`prompts.if_${x}`)}</span></div>)}
              </div>
            )}
            {p.locked && (
              <div className="prompts-fixed">
                <div className="prompts-fixed-head">{t("prompts.locked")}</div>
                <p>{p.locked}</p>
              </div>
            )}
            {changed && (
              <label className="field"><span>{t("prompts.note")}</span>
                {/* Enter does not submit the settings form around this page. */}
                <input className="input" maxLength={300} value={note} placeholder={t("prompts.note_ph")} onChange={(e) => setNote(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }} /></label>
            )}
            <div className="prompts-foot">
              <button type="button" className="btn" disabled={see.isPending} onClick={() => see.mutate()}>{t("prompts.preview")}</button>
              {changed && <button type="button" className="btn" disabled={save.isPending} onClick={() => { setDraft(null); save.reset(); }}>{t("common.cancel")}</button>}
              <button type="button" className="btn primary" disabled={!changed || !draft?.trim() || save.isPending}
                onClick={() => save.mutate()}>{t("prompts.save", { n: next })}</button>
            </div>
          </> : <PromptVersions prompt={p} base={base} pending={activate.isPending} onRestore={(n) => activate.mutate(n)} />}
        </div>
      </SetSection>
      {preview !== null && (
        <Modal title={t("prompts.preview")} onClose={() => setPreview(null)}
          footer={<button type="button" className="btn" onClick={() => setPreview(null)}>{t("common.close")}</button>}>
          <p className="muted" style={{ margin: 0 }}>{t("prompts.preview_hint")}</p>
          <pre className="prompts-preview">{preview}</pre>
        </Modal>
      )}
    </div>
  );
}
