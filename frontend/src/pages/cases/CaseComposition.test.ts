import { expect, it } from "vitest";
import type { Verdict } from "../../api/types";
import type { CaseDetail } from "./api";
import { caseHead, partsOf, pendingOf, undecidedOf, unsettledOf } from "./CaseComposition";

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

it("the approval leaves in the case those that arrived after the verdict, not those it left out or the analyst decided", () => {
  const verdict = { chain: { role: null, alarms: [{ alarm_id: "a", ref: "#1333", title: "", role: "C2" }], assessed: ["a", "b"] } } as unknown as Verdict;
  const left = (drops: boolean, overrides: [string, boolean][] = []) =>
    undecidedOf({ drops_left_out: drops }, pendingOf(kase, verdict), new Map(overrides)).map((p) => p.id);
  expect(left(true)).toEqual(["c"]);
  expect(left(false)).toEqual(["b", "c"]); // the organization keeps in the case those left out
  expect(left(true, [["c", true]])).toEqual([]); // the analyst decided it
});

it("of what the approval closes, those nobody analysed and those found to be something else are named", () => {
  const found = (outcome: string | null) => ({ found: { outcome } });
  const c = { ...kase, alarms: [alarm("m", "#1"), { ...alarm("a", "#2"), not_analysed: true }, { ...alarm("b", "#3"), not_analysed: true },
    { ...alarm("c", "#4"), case_status: "confirmed", ...found(null) }, { ...alarm("d", "#5"), case_status: "confirmed", ...found("true_positive_malicious") },
    { ...alarm("e", "#6"), case_status: "confirmed", not_analysed: true }] } as unknown as CaseDetail;
  const { unseen, different } = unsettledOf(c, new Set(["a"]), "true_positive_malicious"); // the analyst took "b" out
  expect(unseen.map((a) => a.id)).toEqual(["e", "a"]);
  expect(different.map((a) => a.id)).toEqual(["c"]);
});

it("a link without proof stays to assess, with why, and the approval leaves it in the case", () => {
  const verdict = { chain: { role: null, alarms: [{ alarm_id: "a", ref: "#1333", title: "", role: "C2", steps: [7] }], assessed: ["a", "b"],
    unproven: [{ alarm_id: "c", ref: null, title: "", role: "C2", reason: "Same technique.", why: "Another host." }] } } as unknown as Verdict;
  const pending = pendingOf(kase, verdict);
  expect(pending.map((p) => [p.id, p.linked, p.proof, p.unproven])).toEqual([["a", true, [7], null], ["b", false, [], null], ["c", false, [], { why: "Another host." }]]);
  expect(pending[2].reason).toBe("Same technique.");
  expect(partsOf(kase, pending).at(-1)).toEqual(["later", [kase.alarms[3]]]);
  expect(undecidedOf({ drops_left_out: true }, pending, new Map()).map((p) => p.id)).toEqual(["c"]);
});
