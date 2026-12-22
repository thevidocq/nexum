import type { TFunction } from "i18next";

export interface PromptItem {
  key: string;
  group: string;
  /** Whose text is in use: this level's own, the platform's, or the one of the release. */
  source: "own" | "platform" | "original";
  version: number | null;
  changed_at: string | null;
  author: string | null;
  /** The text it was written on (platform or release) has changed since. */
  base_changed: boolean;
}

export interface PromptVersion { number: number; text: string; note: string | null; author: string; created_at: string; active: boolean }

export interface PromptDetail {
  key: string;
  group: string;
  text: string;
  base: { level: "platform" | "original"; text: string; version: number | null };
  release: string;
  active: number | null;
  /** What this page saw; a change made on an older view is refused. */
  revision: string;
  base_changed: boolean;
  locked: string | null;
  variables: string[];
  conditions: string[];
  versions: PromptVersion[];
}

/** A prompt's name: guidance by category, Mentis questions by language, the others by key. */
export function promptName(t: TFunction, key: string): string {
  const [group, name, lang] = key.split(".");
  if (group === "guidance") return t(`category.${name}`);
  if (group === "mentis") return `${t(`prompts.mentis_${name}`)} · ${t(`prompts.lang_${lang}`)}`;
  if (group === "tool") return t(`prompts.tool_${name}`);
  return t(`prompts.name_${key}`);
}
