import type { CaseAnalysis } from "../../api/types";
import { describe, expect, it } from "vitest";
import type { InvestigationSummary } from "../../api/types";
import { analysisIn, analysisText, isAnalysed } from "./analysed";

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
  const going = [{ alarm_id: "1", ref: "#1", status: "queued", with: ["#3"], with_ids: ["3"] }, { alarm_id: "2", ref: "#2", status: "running" }] as unknown as CaseAnalysis[];
  expect(analysisIn({ id: "2", ref: "#2" }, going).own?.status).toBe("running");
  expect(analysisIn({ id: "3", ref: "#3" }, going)).toEqual({ withRef: "#1" });
  expect(analysisIn({ id: "4", ref: null }, going)).toEqual({ withRef: undefined });
});

it("says that the investigation of the case is about identical alarms, and once over with which one each was assessed", () => {
  const going = [{ run_id: null, alarm_id: "1", ref: "#1", status: "here", with_ids: ["2"] }] as unknown as CaseAnalysis[];
  expect(analysisIn({ id: "1", ref: "#1" }, going).own?.status).toBe("here");
  expect(analysisIn({ id: "2", ref: "#2" }, going).own?.status).toBe("here");
  expect(analysisIn({ id: "2", ref: "#2" }, going, false)).toEqual({ withRef: "#1" });
  const own = [{ run_id: "r", alarm_id: "1", ref: "#1", status: "running", with_ids: ["2"] }] as unknown as CaseAnalysis[];
  expect(analysisIn({ id: "2", ref: "#2" }, own)).toEqual({ withRef: "#1", going: true });
});

describe("analysisIn", () => {
  const analyses = [{ alarm_id: "1", ref: "#1", with: ["#2"], with_ids: undefined }] as unknown as CaseAnalysis[];
  it("says with which alarm one was assessed, also once the investigation is over", () => {
    expect(analysisIn({ id: "2", ref: "#2" }, analyses, false)).toEqual({ withRef: "#1" });
    expect(analysisIn({ id: "1", ref: "#1" }, analyses, false)).toEqual({});
    expect(analysisIn({ id: "1", ref: "#1" }, analyses).own?.alarm_id).toBe("1");
    expect(analysisIn({ id: "3", ref: "#3" }, analyses, false)).toEqual({ withRef: undefined });
  });
});
