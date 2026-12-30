import { expect, it } from "vitest";
import type { CaseDetail } from "./api";
import { reopens } from "./reopens";

it("reopens with the case the alarms closed with its outcome", () => {
  const alarm = (id: string, state: string, outcome: string | null, duplicate_of: object | null = null) => ({ id, state, outcome, duplicate_of });
  const kase = { outcome: "true_positive_malicious", alarms: [alarm("1", "closed", "true_positive_malicious"), alarm("2", "closed", "benign"),
    alarm("3", "closed", "duplicate", { id: "1", ref: "#1" }), alarm("4", "new", null)] } as unknown as CaseDetail;
  const { again, stay } = reopens(kase);
  expect(again.map((a) => a.id)).toEqual(["1"]);
  expect(stay.map((a) => a.id)).toEqual(["2"]);
});
