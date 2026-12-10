import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Text written by a model or by Mentis (headings, lists, tables, bold), rendered as markdown. Raw HTML in it is
 *  not rendered (react-markdown's default), and links open in a new tab. */
export function Markdown({ text, className = "" }: { text: string; className?: string }) {
  return (
    <div className={`md ${className}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}
        components={{ a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a> }}>
        {text}
      </ReactMarkdown>
    </div>
  );
}
