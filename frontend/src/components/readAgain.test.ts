import { QueryClient } from "@tanstack/react-query";
import { expect, it } from "vitest";
import { readAgain } from "./readAgain";

it("marks the pages and the lists of alarms and cases as old, each once, and nothing else", async () => {
  const qc = new QueryClient();
  const keys = [["alarm", "a"], ["case", "c"], ["investigations", "c"], ["investigations", "a"], ["journal", "a", null], ["alarms", {}],
    ["alarm-counts"], ["cases", {}], ["case-counts"]];
  for (const k of [...keys, ["me"], ["organizations"]]) qc.setQueryData(k, 1);
  await readAgain(qc, ["investigations", "c"]);
  for (const k of keys) expect(qc.getQueryState(k)?.isInvalidated, String(k)).toBe(true);
  expect(qc.getQueryState(["me"])?.isInvalidated).toBe(false);
  expect(qc.getQueryState(["organizations"])?.isInvalidated).toBe(false);
});
