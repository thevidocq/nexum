// The guide, from the Markdown files in this folder: one folder per language, one file per topic. A topic is here once, with
// who reads it: those who have one of its permissions (everyone when it has none). The Super Admin reads all of it, to help
// the users of the tenants.

const files = import.meta.glob("./*/*.md", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

export const LANGUAGES = ["en", "it"] as const;

export interface Topic { id: string; perms?: string[] }

export const GROUPS: { id: string; topics: Topic[] }[] = [
  { id: "start", topics: [{ id: "intro" }, { id: "account" }, { id: "roles" }] },
  { id: "flows", topics: [
    { id: "flow-alarm", perms: ["alarm.read"] },
    { id: "flow-states", perms: ["alarm.read"] },
    { id: "flow-case", perms: ["alarm.read"] },
    { id: "flow-agent", perms: ["ai.use"] },
    { id: "flow-queries", perms: ["ai.use"] },
    { id: "flow-case-verdict", perms: ["ai.use"] },
    { id: "flow-case-approval", perms: ["ai.use"] },
    { id: "flow-source-update", perms: ["ai.use"] },
    { id: "flow-ingestion", perms: ["connector.read"] },
    { id: "flow-new-organization", perms: ["organization.manage"] },
    { id: "architecture", perms: ["connector.read"] },
  ] },
  { id: "operations", topics: [
    { id: "queue", perms: ["alarm.read"] },
    { id: "alarm", perms: ["alarm.read"] },
    { id: "cases", perms: ["alarm.read"] },
    { id: "investigation", perms: ["ai.use"] },
    { id: "verdict", perms: ["ai.use"] },
    { id: "attack-graph", perms: ["ai.use"] },
  ] },
  { id: "administration", topics: [
    { id: "organizations", perms: ["organization.manage"] },
    { id: "sources", perms: ["connector.read"] },
    { id: "integrations", perms: ["connector.read"] },
    { id: "users", perms: ["user.manage"] },
    { id: "ai", perms: ["settings.manage"] },
    { id: "prompts", perms: ["settings.manage"] },
    { id: "guardrails", perms: ["settings.manage"] },
    { id: "settings", perms: ["settings.manage"] },
  ] },
  { id: "governance", topics: [
    { id: "status", perms: ["connector.read"] },
    { id: "audit", perms: ["audit.read"] },
  ] },
  { id: "platform", topics: [
    { id: "platform-tenants", perms: ["platform.manage"] },
    { id: "platform-ai", perms: ["platform.manage"] },
  ] },
  { id: "reference", topics: [{ id: "outcomes", perms: ["alarm.read"] }, { id: "glossary" }, { id: "trouble" }] },
];

export const bodyOf = (language: string, id: string): string => files[`./${language}/${id}.md`] ?? files[`./en/${id}.md`] ?? "";
export const titleOf = (body: string): string => /^#\s+(.*)$/m.exec(body)?.[1] ?? "";
export const topicFiles = (language: string): string[] =>
  Object.keys(files).filter((p) => p.startsWith(`./${language}/`)).map((p) => p.slice(language.length + 3, -3)).sort();

/** The topics a person reads, by group; a group with none is left out. */
export function guideFor(can: (perm: string) => boolean): typeof GROUPS {
  const all = can("platform.manage");
  return GROUPS.map((g) => ({ ...g, topics: g.topics.filter((t) => all || !t.perms || t.perms.some(can)) })).filter((g) => g.topics.length);
}
