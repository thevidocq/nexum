import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import ReactMarkdown, { type Components } from "react-markdown";
import { Link, useSearchParams } from "react-router-dom";
import remarkGfm from "remark-gfm";
import { useAuth } from "../auth/AuthContext";
import { Flow } from "../components/Flow";
import { Icon, Wordmark } from "../components/Icon";
import { useEscape } from "../components/useEscape";
import { bodyOf, guideFor, titleOf } from "../help";
import { helpReturn } from "../layouts/helpReturn";

const PARTS: Components = {
  pre: ({ children }) => <>{children}</>,
  code: ({ className, children }) => (className === "language-flow" ? <Flow source={String(children)} /> : <code>{children}</code>),
};

/** The guide of Nexum, as in Mentis: its topics take the place of the menu, by what the person may do. */
export function Help() {
  const { t, i18n } = useTranslation();
  const { me, can } = useAuth();
  const [params] = useSearchParams();
  const [menuOpen, setMenuOpen] = useState(false);
  useEscape(menuOpen, () => setMenuOpen(false));
  const main = useRef<HTMLElement>(null);
  const language = i18n.resolvedLanguage ?? "en";
  const groups = guideFor(can).map((g) => ({ ...g, topics: g.topics.map((x) => ({ id: x.id, title: titleOf(bodyOf(language, x.id)) })) }));
  const all = groups.flatMap((g) => g.topics);
  const at = Math.max(0, all.findIndex((x) => x.id === params.get("topic")));
  const topic = all[at];
  useEffect(() => {
    main.current?.scrollTo(0, 0);
    setMenuOpen(false);
    document.querySelector(".nav a.active")?.scrollIntoView({ block: "nearest" });
  }, [topic.id]);
  if (!me) return null;
  // A link goes to another topic; to one the reader does not have, it is only text.
  const link: Components["a"] = ({ href, children }) => (
    all.some((x) => href === `?topic=${x.id}`) ? <Link to={href!}>{children}</Link> : <>{children}</>);
  const near = [all[at - 1], all[at + 1]];
  return (
    <div className="app">
      <header className="topbar">
        <button type="button" className="icon-btn menu-toggle" aria-label={t("help.topics")} aria-expanded={menuOpen}
          onClick={() => setMenuOpen((o) => !o)}>
          <Icon name={menuOpen ? "x" : "menu"} size={20} />
        </button>
        <Link to="/" aria-label={t("nav.home")}><Wordmark /></Link>
        <span className="tenant">{t("help.title")}</span>
      </header>
      {menuOpen && <div className="nav-backdrop" onClick={() => setMenuOpen(false)} />}
      <aside className={`sidebar${menuOpen ? " open" : ""}`}>
        <div className="brand">
          <Link to="/" aria-label={t("nav.home")}><Wordmark /></Link>
          <span className="brand-version">v{__APP_VERSION__}</span>
        </div>
        <div className="sidebar-context">
          <div className="eyebrow">{t("help.title")}</div>
          <strong className="context-name">{t(`roles.${me.role}`)}</strong>
        </div>
        <nav className="nav" aria-label={t("help.topics")}>
          {groups.map((g) => (
            <div key={g.id} className="nav-group">
              <div className="sec">{t(`help.group.${g.id}`)}</div>
              {g.topics.map((x) => (
                <Link key={x.id} to={`?topic=${x.id}`} className={x === topic ? "active" : undefined}
                  aria-current={x === topic ? "page" : undefined}>
                  <span className="nav-label" title={x.title}>{x.title}</span>
                </Link>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-footer">
          <Link to={helpReturn()} className="help-back"><Icon name="arrow-left" />{t("help.back")}</Link>
        </div>
      </aside>
      <main className="main" ref={main}>
        <article className="md help">
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ ...PARTS, a: link }}>{bodyOf(language, topic.id)}</ReactMarkdown>
          <nav className="help-near" aria-label={t("help.topics")}>
            {near[0] ? <Link to={`?topic=${near[0].id}`}>← {near[0].title}</Link> : <span />}
            {near[1] && <Link to={`?topic=${near[1].id}`}>{near[1].title} →</Link>}
          </nav>
        </article>
      </main>
    </div>
  );
}
