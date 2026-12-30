import { describe, expect, it } from "vitest";
import type { CaseAnalysis, Investigation } from "../../../api/types";
import { analysesDone, waitedFor } from "./CaseAnalyses";

const t = (key: string, o?: Record<string, unknown>) => `${key}:${String(o?.ref)}+${String(o?.refs)}`;
const line = (ref: string, status: CaseAnalysis["status"], more: Partial<CaseAnalysis> = {}) =>
  ({ run_id: ref, alarm_id: ref, ref, title: ref, status, ...more }) as CaseAnalysis;
const run = (...analyses: CaseAnalysis[]) => ({ status: "queued", analyses }) as unknown as Investigation;

describe("a case's investigation that waits for those of its alarms", () => {
  it("names the alarms it waits for, with those assessed together", () => {
    expect(waitedFor(run(line("#1", "running", { with: ["#2", "#5"] }), line("#3", "queued", { with: [] }), line("#4", "succeeded")), t))
      .toBe("investigation.waits_with:#1+#2, #5, #3");
  });

  it("counts the analyses of this run: not those of before, nor the alarms it assesses itself", () => {
    expect(analysesDone(run(line("#1", "succeeded"), line("#2", "failed"), line("#3", "running"),
      line("#4", "succeeded", { kept: true }), line("#5", "here", { run_id: null })))).toEqual({ done: 2, total: 3 });
  });
});
