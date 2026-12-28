import { expect, it } from "vitest";
import type { Verdict } from "../../api/types";
import type { CaseDetail } from "./api";
import { caseHead, partsOf, pendingOf } from "./CaseComposition";

const alarm = (id: string, ref: string | null) => ({ id, ref, title: `Title ${id}`, duplicate_of: null, case_status: "to_verify" });
const kase = { ref: "CASE-164", main_alarm_id: "m",
  alarms: [alarm("m", "#1349"), alarm("a", "#1333"), alarm("b", "#99"), alarm("c", null)] } as unknown as CaseDetail;

it("the first line names the lead, then the others by number", () => {
  expect(caseHead(kase, [{ ref: "#1333", title: "" }, { ref: "#99", title: "" }])).toBe("**Nexum CASE-164** · #1349, #99, #1333");
});

it("each alarm has the reason the investigation gave, linked or not; an earlier verdict has none", () => {
  const verdict = { chain: { role: null, alarms: [{ alarm_id: "a", ref: "#1333", title: "", role: "C2", reason: "Same host." }],
    assessed: ["a", "b"], left_out: [{ alarm_id: "b", reason: "A planned scan." }] } } as unknown as Verdict;
  expect(pendingOf(kase, verdict).map((p) => [p.id, p.linked, p.reason])).toEqual([["a", true, "Same host."], ["b", false, "A planned scan."], ["c", false, null]]);
  const old = { chain: { role: null, alarms: [{ alarm_id: "a", ref: "#1333", title: "", role: "C2" }], assessed: ["a"] } } as unknown as Verdict;
  expect(pendingOf(kase, old).every((p) => p.reason === null)).toBe(true);
});

it("each alarm is once, by what the verdict says it is, the main threat first", () => {
  const verdict = { chain: { role: null, alarms: [{ alarm_id: "a", ref: "#1333", title: "", role: "C2" }], assessed: ["a", "b"] } } as unknown as Verdict;
  const parts = partsOf(kase, pendingOf(kase, verdict)).map(([part, list]) => [part, list.map((a) => a.id)]);
  expect(parts).toEqual([["same", ["m", "a"]], ["other", ["b"]], ["later", ["c"]]]);
});
