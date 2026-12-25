// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { api, ApiError } from "../../api/client";
import { ToastProvider } from "../../components/Feedback";
import "../../i18n";
import { AlarmDetail } from "./Detail";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
vi.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ me: { id: "u1" }, can: (p: string) => p !== "ai.use" }) }));

const alarm = { id: "a1", version: 1, state: "acknowledged", severity: "high", source_severity: "high", title: "Impossible travel",
  owner: { id: "u1", name: "Ana" }, organization: { id: "o1", name: "Org" }, connector: { id: "c1", name: "SRC" }, source_type: "sentinel",
  created_at: "2026-12-25T00:00:00Z", entities: [], products: [], mitre_tactics: [], mitre_techniques: [], series: [] };

it("keeps the page and the note being written when a refresh fails for now, not when the alarm is gone", async () => {
  let error: ApiError | null = null;
  vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    if (error) throw error;
    return (path === "/api/v1/alarms/a1" ? alarm : []) as never;
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  await act(async () => root.render(
    <QueryClientProvider client={qc}><MemoryRouter initialEntries={["/alarms/a1"]}><ToastProvider><Routes>
      <Route path="/alarms/:id" element={<AlarmDetail />} /></Routes></ToastProvider></MemoryRouter></QueryClientProvider>));
  await vi.waitFor(() => expect(host.querySelector(".head-actions .btn.primary")).not.toBeNull());
  await act(async () => host.querySelector<HTMLButtonElement>(".head-actions .btn.primary")!.click());
  const note = document.querySelector<HTMLTextAreaElement>("#close-form textarea")!;
  const refresh = () => act(async () => { await qc.refetchQueries({ queryKey: ["alarm", "a1"] }); });

  error = new ApiError(503, "service_unavailable", "down", null);
  await refresh();
  await vi.waitFor(() => expect(host.querySelector(".alert.error")).not.toBeNull());
  expect(document.querySelector("#close-form textarea")).toBe(note); // the same field, with its text

  error = new ApiError(404, "alarm_not_found", "gone", null);
  await refresh();
  await vi.waitFor(() => expect(document.querySelector("#close-form")).toBeNull());
  act(() => root.unmount());
});
