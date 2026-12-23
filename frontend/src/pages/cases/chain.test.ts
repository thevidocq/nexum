import { expect, it } from "vitest";
import type { CaseAlarm, CaseDetail } from "./api";
import { phases, toVerify } from "./chain";

const alarm = (id: string, title: string, tactics: string[], hour: number, extra: Partial<CaseAlarm> = {}) => ({
  id, ref: `#${id}`, title, mitre_tactics: tactics, first_event_at: `2026-12-16T${String(hour).padStart(2, "0")}:00:00Z`,
  duplicate_of: null, case_status: "to_verify", ...extra } as CaseAlarm);

const kase = { lead_alarm_id: "1", tactics: ["InitialAccess", "Execution", "Impact"], alarms: [
  alarm("4", "Travel", ["InitialAccess"], 9), alarm("1", "Travel", ["InitialAccess"], 1), alarm("2", "Binary", ["Execution", "Impact"], 3),
  alarm("3", "Travel", ["InitialAccess"], 2, { duplicate_of: { id: "1", ref: "#1" } }), alarm("5", "Odd", [], 5, { case_status: "confirmed" }),
] } as unknown as CaseDetail;

it("puts each alarm in one phase, in time order, the same titles together", () => {
  const out = phases(kase);
  expect(out.phases.map((p) => [p.tactic, p.groups.map((g) => [g.title, g.alarms.map((a) => a.id)])])).toEqual([
    ["InitialAccess", [["Travel", ["1", "4"]]]], ["Execution", [["Binary", ["2"]]]], ["", [["Odd", ["5"]]]]]);
});

it("names the tactics that are no alarm's first one", () => {
  expect(phases(kase).elsewhere.map((x) => [x.tactic, x.alarms.map((a) => a.id)])).toEqual([["Impact", ["2"]]]);
});

it("counts what is left to verify without the lead", () => {
  expect(toVerify(kase.alarms.filter((a) => !a.duplicate_of), kase.lead_alarm_id)).toBe(2);
});
