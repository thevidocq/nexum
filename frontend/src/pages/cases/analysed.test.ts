import type { CaseAnalysis } from "../../api/types";
import { describe, expect, it } from "vitest";
import type { InvestigationSummary } from "../../api/types";
import { analysedOf, analysisGoing, analysisText, isAnalysed } from "./analysed";

const t = (key: string) => key;
const of = (over: Partial<InvestigationSummary>) => ({ investigation: { status: "succeeded", review_state: null, error_code: null, outcome: "benign",
  confidence: 0.87, open_questions: 0, ...over } as InvestigationSummary });

describe("the analysis of an alarm of a case", () => {
  it("is its verdict, before the case has one", () => {
    expect(analysisText(of({}), t)).toBe("outcome_short.benign 87%");
    expect(isAnalysed(of({}))).toBe(true);
  });
  it("says why there is none", () => {
    expect(analysisText({ investigation: null }, t)).toBe("cases.not_analysed");
    expect(analysisText(of({ status: "running", outcome: null }), t)).toBe("investigation.out_running");
    expect(analysisText(of({ status: "failed", error_code: "stopped" }), t)).toBe("investigation.out_stopped");
    expect(isAnalysed(of({ status: "failed" }))).toBe(false);
    expect(analysisText(of({ review_state: "rejected" }), t)).toBe("review.state_rejected");
    expect(isAnalysed(of({ review_state: "rejected" }))).toBe(false);
  });
});

it("finds the analysis of an alarm while its case is investigated: its own, or the one it is assessed with", () => {
  const going = [{ alarm_id: "1", ref: "#1", status: "queued", with: ["#3"] }, { alarm_id: "2", ref: "#2", status: "running" }] as unknown as CaseAnalysis[];
  expect(analysisGoing({ id: "2", ref: "#2" }, going).own?.status).toBe("running");
  expect(analysisGoing({ id: "3", ref: "#3" }, going)).toEqual({ withRef: "#1" });
  expect(analysisGoing({ id: "4", ref: null }, going)).toEqual({ withRef: undefined });
});

it("counts alarms, not analyses, while the case is investigated", () => {
  const verdict = of({}).investigation, none = { investigation: null, duplicate_of: null };
  const alarms = [{ id: "1", ref: "#1", investigation: verdict, duplicate_of: null }, { id: "2", ref: "#2", investigation: verdict, duplicate_of: null },
    { id: "3", ref: "#3", ...none }, { id: "4", ref: "#4", ...none }, { id: "5", ref: "#5", ...none, duplicate_of: { id: "3", ref: "#3" } }];
  // #1 stands for #2, that has a verdict of its own; #3 is being analysed and stands for #4.
  const going = (three: string) => [{ alarm_id: "1", ref: "#1", status: "succeeded", kept: true, with: ["#2"] },
    { alarm_id: "3", ref: "#3", status: three, with: ["#4"] }] as unknown as CaseAnalysis[];
  expect(analysedOf(alarms, going("running"))).toEqual({ done: 2, total: 4 });
  expect(analysedOf(alarms, going("succeeded"))).toEqual({ done: 4, total: 4 });
});
