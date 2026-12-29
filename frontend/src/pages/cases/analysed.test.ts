import { describe, expect, it } from "vitest";
import type { InvestigationSummary } from "../../api/types";
import { analysisText, isAnalysed } from "./analysed";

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
