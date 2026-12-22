import { useQuery } from "@tanstack/react-query";
import { Fragment } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { api } from "../../../api/client";
import { ErrorAlert } from "../../../components/Feedback";
import { formatDateTime } from "../../../i18n";
import { PromptPage } from "./PromptPage";
import { promptName, type PromptItem } from "./types";

const GROUPS = ["investigation", "guidance", "mentis", "tools"] as const;

/** The prompts of a level (tenant or platform): the list, or the one chosen (in the URL) on the whole width. */
export function PromptsPanel({ endpoint }: { endpoint: string }) {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const open = params.get("prompt");
  const show = (key: string | null) => setParams((p) => {
    const n = new URLSearchParams(p);
    n.delete("versions");
    if (key) n.set("prompt", key); else n.delete("prompt");
    return n;
  });
  const list = useQuery({ queryKey: ["prompts", endpoint], queryFn: () => api.get<PromptItem[]>(endpoint) });
  if (open) return <PromptPage key={open} endpoint={endpoint} name={open} onBack={() => show(null)} />;
  return (
    <>
      <p className="muted" style={{ margin: 0 }}>{t("prompts.intro")}</p>
      <ErrorAlert error={list.error} />
      {list.data && (
        <section className="panel">
          <div className="table-wrap">
            <table className="tbl prompts-tbl">
              <thead><tr><th>{t("prompts.prompt")}</th><th>{t("prompts.in_use")}</th><th>{t("prompts.changed_at")}</th><th>{t("prompts.author")}</th></tr></thead>
              <tbody>
                {GROUPS.map((g) => (
                  <Fragment key={g}>
                    <tr className="group-row"><td colSpan={4}>{t(`prompts.group_${g}`)}</td></tr>
                    {list.data.filter((p) => p.group === g).map((p) => (
                      <tr key={p.key} className="clickable" onClick={() => show(p.key)}>
                        <td><button type="button" className="link-btn prompts-name">{promptName(t, p.key)}</button></td>
                        <td className={p.source === "original" ? "muted" : ""}>
                          {p.source === "original" ? t("prompts.original")
                            : t(p.source === "own" ? "prompts.customized_v" : "prompts.platform_v", { n: p.version })}
                          {p.base_changed && <div className="tag warn">{t("prompts.base_changed_short")}</div>}
                        </td>
                        <td className="mono muted">{p.changed_at ? formatDateTime(p.changed_at) : "—"}</td>
                        <td className={p.author ? "" : "muted"}>{p.author ?? "—"}</td>
                      </tr>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}
