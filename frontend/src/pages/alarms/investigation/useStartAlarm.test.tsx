// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../../../api/client";
import "../../../i18n";
import type { CaseDetail } from "../../cases/api";
import type { InvestigationApi } from "../useInvestigation";
import { caseGoing, useStartAlarm } from "./useStartAlarm";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
afterEach(() => { document.body.innerHTML = ""; vi.restoreAllMocks(); });

const alarm = (id: string, duplicate = false) => ({ id, investigation: null, duplicate_of: duplicate ? { id: "1", ref: null } : null });
const kase = (over: object = {}) => ({ id: "c1", ref: "CASE-1", state: "new", investigation: null, alarms: [alarm("1"), alarm("2")], ...over }) as unknown as CaseDetail;

function page(inCase?: CaseDetail) {
  document.body.innerHTML = "";
  const alone = vi.fn();
  const inv = { start: { mutate: alone } } as unknown as InvestigationApi;
  function Page() {
    const { start, dialog } = useStartAlarm(inv, inCase);
    return <><button id="start" type="button" onClick={start}>Start</button>{dialog}</>;
  }
  const root = createRoot(document.body.appendChild(document.createElement("div")));
  act(() => root.render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/"]}><Routes>
    <Route path="/" element={<Page />} /><Route path="/cases/:id" element={<p id="case">case</p>} /></Routes></MemoryRouter></QueryClientProvider>));
  act(() => document.getElementById("start")!.click());
  return { alone, choices: [...document.querySelectorAll<HTMLButtonElement>(".modal-foot button")] };
}

it("starts at once an alarm on its own: in no case, in a closed one, or with duplicates only", () => {
  for (const c of [undefined, kase({ state: "closed" }), kase({ alarms: [alarm("1"), alarm("2", true)] })]) {
    const { alone, choices } = page(c);
    expect([alone.mock.calls.length, choices.length]).toEqual([1, 0]);
  }
});

it("asks for an alarm in a case, and starts the alarm alone", () => {
  const post = vi.spyOn(api, "post");
  const { alone, choices } = page(kase());
  expect([alone.mock.calls.length, choices.length]).toEqual([0, 2]);
  act(() => choices[0].click());
  expect(alone).toHaveBeenCalledOnce();
  expect(post).not.toHaveBeenCalled();
  expect(document.querySelector(".modal")).toBeNull();
});

it("starts the whole case and opens it", async () => {
  const post = vi.spyOn(api, "post").mockResolvedValue({} as never);
  const { alone, choices } = page(kase());
  await act(async () => choices[1].click());
  await vi.waitFor(() => expect(document.getElementById("case")).not.toBeNull());
  expect(post.mock.calls[0][0]).toBe("/api/v1/cases/c1/investigations");
  expect(alone).not.toHaveBeenCalled();
});

it("knows a case being analysed", () => {
  expect(caseGoing(kase({ investigation: { status: "queued" } }))).toBe(true);
  expect(caseGoing(kase({ investigation: { status: "succeeded" } }))).toBe(false);
  expect(caseGoing(undefined)).toBe(false);
});
