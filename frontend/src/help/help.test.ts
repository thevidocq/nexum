import { describe, expect, it } from "vitest";
import { iconPath } from "../components/Icon";
import en from "../i18n/en.json";
import itTexts from "../i18n/it.json";
import { bodyOf, GROUPS, guideFor, LANGUAGES, titleOf, topicFiles } from "./index";
import { centerOf, nameLines, parseFlow, route, SIZE, type Step } from "./flow";

const TOPICS = GROUPS.flatMap((g) => g.topics.map((t) => t.id));
const TEXTS = { en, it: itTexts };
const flowOf = (body: string) => /```flow\n([\s\S]*?)```/.exec(body)?.[1];
const pages = LANGUAGES.flatMap((l) => TOPICS.map((id) => [l, id] as const));
const flows = pages.filter(([l, id]) => flowOf(bodyOf(l, id)));

/** Whether a straight piece of an arrow goes over a step: its box and its name. */
function crosses(a: { x: number; y: number }, b: { x: number; y: number }, s: Step): boolean {
  const c = centerOf(s), half = SIZE.box / 2;
  return Math.max(a.x, b.x) > c.x - half && Math.min(a.x, b.x) < c.x + half
    && Math.max(a.y, b.y) > c.y - half && Math.min(a.y, b.y) < c.y + half + SIZE.name;
}

describe("the guide", () => {
  it.each(LANGUAGES)("has every topic, and no other file, in %s", (l) => {
    expect(topicFiles(l)).toEqual([...TOPICS].sort());
  });

  it.each(pages)("%s/%s has a title, and links to topics there are", (l, id) => {
    const body = bodyOf(l, id);
    expect(titleOf(body)).not.toBe("");
    for (const [, to] of body.matchAll(/\]\(([^)]*)\)/g)) expect(TOPICS.map((t) => `?topic=${t}`)).toContain(to);
  });

  it.each(TOPICS)("%s has the same parts in every language", (id) => {
    const shape = (l: string) => bodyOf(l, id).split("\n").filter((line) => /^(#|\||```)/.test(line)).map((line) => line[0]).join("");
    expect(shape("it")).toBe(shape("en"));
  });

  it.each(LANGUAGES)("names every guardrail in %s", (l) => {
    for (const name of Object.values(TEXTS[l].guardrails.name)) expect(bodyOf(l, "guardrails")).toContain(`| **${name}** |`);
  });

  // The register of a manual: roles, not "you" or "colleague". The names of the interface and quoted examples are left out.
  it.each(pages)("%s/%s speaks of roles", (l, id) => {
    const text = bodyOf(l, id).replace(/\*\*?[^*\n]+\*\*?/g, "").replace(/«[^»]*»|"[^"]*"/g, "");
    const informal = l === "it"
      ? /(?<![\p{L}'])(tu|te|ti|tuo|tua|tuoi|tue|colleg[ah]i?|puoi|devi|vuoi|hai|vedi|trovi|leggi|scegli|premi|apri|scrivi|clicca)(?!\p{L})/iu
      : /\b(you|your|yours|colleagues?)\b/i;
    expect(informal.exec(text)?.[0]).toBeUndefined();
  });

  it("shows each person the topics of what they may do", () => {
    const ids = (perms: string[]) => guideFor((p) => perms.includes(p)).flatMap((g) => g.topics.map((t) => t.id));
    expect(ids(["alarm.read"])).toContain("queue");
    expect(ids(["alarm.read"])).not.toContain("verdict");
    expect(ids(["alarm.read", "ai.use"])).toContain("verdict");
    expect(ids(["alarm.read", "ai.use"])).not.toContain("users");
    expect(ids(["platform.manage"])).toEqual(TOPICS);
  });
});

describe("the flows", () => {
  it.each(flows)("%s/%s can be drawn", (l, id) => {
    const flow = parseFlow(flowOf(bodyOf(l, id))!);
    const by = new Map(flow.steps.map((s) => [s.id, s]));
    expect(by.size).toBe(flow.steps.length);
    expect(new Set(flow.steps.map((s) => `${s.lane}.${s.col}`)).size).toBe(flow.steps.length);
    for (const s of flow.steps) {
      expect(s.lane).toBeLessThan(flow.lanes.length);
      expect(iconPath(s.icon), s.icon).not.toBe("");
      expect(nameLines(s.name).length, s.name).toBeLessThanOrEqual(2);
      for (const line of nameLines(s.name)) expect(line.length, line).toBeLessThanOrEqual(17);
      expect(flow.arrows.some((a) => a.from === s.id || a.to === s.id), s.id).toBe(true);
    }
    for (const a of flow.arrows) {
      const from = by.get(a.from)!, to = by.get(a.to)!, points = route(from, to, a.way);
      const over = flow.steps.filter((s) => s !== from && s !== to && points.slice(1).some((p, i) => crosses(points[i], p, s)));
      expect(over.map((s) => s.id), `${a.from} > ${a.to}`).toEqual([]);
    }
  });

  it("are the same in every language", () => {
    for (const id of TOPICS) {
      const shape = (l: string) => { const f = flowOf(bodyOf(l, id)); return f && parseFlow(f).steps.map((s) => [s.id, s.lane, s.col, s.icon, s.person]); };
      expect(shape("it")).toEqual(shape("en"));
    }
  });
});
