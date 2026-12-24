// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { api } from "../api/client";
import { ToastProvider } from "../components/Feedback";
import "../i18n";
import { TenantSettingsPage } from "./Settings";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ refresh: async () => undefined }) }));

it("turning the stalled warning off turns the automatic release off too", async () => {
  const settings = { version: 3, default_language: "en", default_theme: "dark", stalled_warn_hours: 0, stalled_release_hours: 9 };
  vi.spyOn(api, "get").mockResolvedValue(settings);
  const patch = vi.spyOn(api, "patch").mockResolvedValue(settings);
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  await act(async () => root.render(
    <QueryClientProvider client={new QueryClient()}><MemoryRouter><ToastProvider><TenantSettingsPage /></ToastProvider></MemoryRouter></QueryClientProvider>));
  await vi.waitFor(() => expect(host.querySelector<HTMLButtonElement>("button[type=submit]")!.disabled).toBe(false));
  await act(async () => { host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  await vi.waitFor(() => expect(patch).toHaveBeenCalled());
  expect(patch.mock.calls[0][1]).toMatchObject({ stalled_warn_hours: 0, stalled_release_hours: 0 });
  act(() => root.unmount());
});
