import { expect, it } from "vitest";
import { rebase } from "./draft";

const before = { tuning: { enabled: true, days: 30 }, automatic: { enabled: false } };

it("follows the server where nothing is being changed", () => {
  expect(rebase(before, before, { ...before, tuning: { enabled: true, days: 60 } })).toEqual({ ...before, tuning: { enabled: true, days: 60 } });
});

it("keeps the fields being changed and takes the others", () => {
  const draft = { ...before, tuning: { enabled: false, days: 30 } };
  expect(rebase(draft, before, { ...before, tuning: { enabled: true, days: 60 } }).tuning).toEqual({ enabled: false, days: 60 });
});

it("keeps a section being customized or restored", () => {
  const draft: Record<string, object> = { tuning: before.tuning, investigation: { instructions: "Check the VPN" } };
  expect(rebase(draft, before, { ...before })).toEqual(draft);
});
