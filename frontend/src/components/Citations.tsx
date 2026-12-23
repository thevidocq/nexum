import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { Markdown } from "./Markdown";

/** A source of the organization's knowledge base (Mentis) that a text cites as [n], with the passages it stands for. */
export interface Citation {
  n: number;
  document: string | null;
  version?: number | null;
  page?: string | null;
  heading?: string | null;
  passages: string[];
}

interface Run { steps: { data: Record<string, any> }[] }

/** The sources of an investigation (its first run and follow-ups: one numbering), each with all its passages. */
export function citationsOf(runs: Run[]): Citation[] {
  const out = new Map<number, Citation>();
  for (const run of runs) {
    for (const { data } of run.steps) {
      for (const c of (data.context?.citations ?? data.citations ?? []) as Citation[]) {
        const known = out.get(c.n);
        out.set(c.n, known ? { ...known, passages: [...new Set([...known.passages, ...c.passages])] } : c);
      }
    }
  }
  return [...out.values()].filter((c) => c.passages.length > 0);
}

const Context = createContext<Citation[]>([]);
export function CitationsProvider({ citations, children }: { citations: Citation[]; children: ReactNode }) {
  return <Context.Provider value={citations}>{children}</Context.Provider>;
}

const OPEN_MS = 150;
const CLOSE_MS = 200;

/** The number of a source in a text: the pointer over it, or a click, opens the passage it stands for. */
export function Cite({ n }: { n: number }) {
  const { t } = useTranslation();
  const c = useContext(Context).find((x) => x.n === n);
  const [open, setOpen] = useState<false | "hover" | "pinned">(false);
  const [at, setAt] = useState<{ left: number; top: number } | null>(null);
  const mark = useRef<HTMLButtonElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const timer = useRef(0);
  const later = (fn: () => void, ms: number) => { window.clearTimeout(timer.current); timer.current = window.setTimeout(fn, ms); };
  const leave = () => later(() => setOpen((o) => (o === "hover" ? false : o)), CLOSE_MS);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  useLayoutEffect(() => {
    if (!open || !mark.current || !card.current) return;
    const m = mark.current.getBoundingClientRect();
    const b = card.current.getBoundingClientRect();
    const below = m.bottom + 6 + b.height <= window.innerHeight - 8;
    setAt({ left: Math.max(8, Math.min(m.left - 12, window.innerWidth - b.width - 8)), top: below ? m.bottom + 6 : Math.max(8, m.top - b.height - 6) });
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const off = (e: Event) => { if (!card.current?.contains(e.target as Node) && !mark.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", off);
    document.addEventListener("scroll", off, true);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("pointerdown", off); document.removeEventListener("scroll", off, true); document.removeEventListener("keydown", key); };
  }, [open]);
  if (!c) return <>[{n}]</>; // an investigation from before the passages were kept
  const page = /^(?:Page )?(\d+)$/.exec(c.page ?? "")?.[1];
  const where = [c.version && `v${c.version}`, page ? t("citations.page", { page }) : c.page].filter(Boolean).join(" · ");
  return (
    <>
      <button ref={mark} type="button" className="cite" aria-expanded={!!open} aria-label={t("citations.open", { n, document: c.document ?? "" })}
        onPointerEnter={(e) => { if (e.pointerType === "mouse") later(() => setOpen((o) => o || "hover"), OPEN_MS); }} onPointerLeave={leave}
        onClick={() => setOpen((o) => (o === "pinned" ? false : "pinned"))}>{n}</button>
      {open && createPortal(
        <div ref={card} className="cite-card" role="dialog" aria-label={c.document ?? t("citations.source", { n })} style={at ?? { left: 0, top: 0, visibility: "hidden" }}
          onPointerEnter={() => window.clearTimeout(timer.current)} onPointerLeave={leave}>
          <div className="cite-head"><b>{c.document}</b>{where && <span>{where}</span>}</div>
          {c.heading && c.heading !== c.page && <div className="cite-heading">{c.heading}</div>}
          <div className="cite-text">
            {c.passages.map((p, i) => <div key={i} className="cite-passage">{/^\s*\|/m.test(p) ? <Markdown text={p} plain /> : p}</div>)}
          </div>
        </div>, document.body)}
    </>
  );
}

/** A plain text whose [n] are the numbers of its sources, and `…` commands or names as written in the logs. */
export function CitedText({ text }: { text: string }) {
  return <>{text.split(/(\[\d{1,3}\]|`[^`\n]+`)/).map((x, i) => (i % 2 === 0 ? x
    : x.startsWith("`") ? <code key={i} className="inline-code">{x.slice(1, -1)}</code> : <Cite key={i} n={Number(x.slice(1, -1))} />))}</>;
}
