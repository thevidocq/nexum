import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ConfirmButton } from "../../../components/ConfirmButton";
import { formatDateTime } from "../../../i18n";
import { shorten, textDiff } from "./textDiff";
import type { PromptDetail } from "./types";

/** The versions of a prompt, newest first, then the text it starts from; any two compared word by word. */
export function PromptVersions({ prompt: p, base, pending, onRestore }: {
  prompt: PromptDetail; base: string; pending: boolean; onRestore: (number: number | null) => void;
}) {
  const { t } = useTranslation();
  // 0 stands for the text of the level above (platform or release).
  const text = (n: number) => (n === 0 ? p.base.text : p.versions.find((v) => v.number === n)?.text ?? "");
  const inUse = p.active ?? 0;
  const [pair, setPair] = useState<[number, number] | null>(null);
  const previous = p.versions.find((v) => v.number < inUse)?.number ?? 0;
  const [from, to] = pair ?? (inUse ? [previous, inUse] : [0, p.versions[0]?.number ?? 0]);
  const label = (n: number) => `${n ? `v${n}` : base}${n === inUse ? ` · ${t("prompts.current")}` : ""}`;
  const pick = (value: number, onChange: (n: number) => void, name: string) => (
    <select className="input" value={value} aria-label={name} onChange={(e) => onChange(Number(e.target.value))}>
      {[...p.versions.map((v) => v.number), 0].map((n) => <option key={n} value={n}>{label(n)}</option>)}
    </select>
  );
  const pieces = textDiff(text(from), text(to));
  const restore = (n: number | null) => (
    <ConfirmButton className="link-btn" label={t("prompts.restore")} disabled={pending} onConfirm={() => onRestore(n)} />
  );
  const current = <span className="tag ok"> · {t("prompts.current")}</span>;
  return (
    <>
      <div className="table-wrap">
        <table className="tbl">
          <thead><tr><th>{t("prompts.version")}</th><th>{t("prompts.date")}</th><th>{t("prompts.author")}</th><th>{t("prompts.note")}</th><th><span className="sr-only">{t("common.actions")}</span></th></tr></thead>
          <tbody>
            {p.versions.map((v) => (
              <tr key={v.number}>
                <td className="nowrap">v{v.number}{v.active && current}</td>
                <td className="mono">{formatDateTime(v.created_at)}</td>
                <td className="nowrap">{v.author}</td>
                <td>{v.note ?? "—"}</td>
                <td className="actions">{!v.active && restore(v.number)}</td>
              </tr>
            ))}
            <tr>
              <td className="nowrap">{base}{inUse === 0 && current}</td>
              <td className="mono">{p.base.level === "original" ? p.release : "—"}</td>
              <td>{p.base.level === "original" ? "Nexum" : t("prompts.platform")}</td>
              <td>{t(p.base.level === "original" ? "prompts.original_note" : "prompts.platform_note")}</td>
              <td className="actions">{inUse !== 0 && restore(null)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      {p.versions.length > 0 && <>
        <div className="prompts-cmp"><span>{t("prompts.compare")}</span>{pick(from, (n) => setPair([n, to]), t("prompts.compare"))}
          <span>{t("prompts.with")}</span>{pick(to, (n) => setPair([from, n]), t("prompts.with"))}</div>
        <div className="prompts-diff">
          {pieces.length === 1 && pieces[0].kind === "same" ? <span className="muted">{t("prompts.no_difference")}</span>
            : pieces.map((x, i) => (x.kind === "added" ? <ins key={i}>{x.text}</ins> : x.kind === "removed" ? <del key={i}>{x.text}</del>
              : <span key={i}>{shorten(x.text, i === 0, i === pieces.length - 1)}</span>))}
        </div>
      </>}
    </>
  );
}
