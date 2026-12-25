import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Cite } from "./Citations";

/** [2], when it is not a link, as the number of a source (Citations.tsx): each one of several together too ([1][2], which
 *  Markdown reads as one link) and before a colon. A link's definition ([1]: at the start of a line) stays. */
export const withSources = (text: string) => text.replace(/^ {0,3}\[\d{1,3}\]:|\[(\d{1,3})\](?!\(|\[(?!\d{1,3}\]))/gm,
  (all, n?: string) => (n ? `[${n}](#cite-${n})` : all));

/** Text written by a model or by Mentis (headings, lists, tables, bold), rendered as markdown. Raw HTML in it is
 *  not rendered (react-markdown's default), and links open in a new tab. Its [n] open the source they stand for;
 *  `plain`: they are left as written (the text of a source). */
export function Markdown({ text, className = "", plain }: { text: string; className?: string; plain?: boolean }) {
  return (
    <div className={`md ${className}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}
        components={{ a: ({ href, children }) => (href?.startsWith("#cite-") ? <Cite n={Number(href.slice(6))} />
          : <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>) }}>
        {plain ? text : withSources(text)}
      </ReactMarkdown>
    </div>
  );
}
