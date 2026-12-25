// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { api, ApiError } from "../../api/client";
import { ToastProvider } from "../../components/Feedback";
import "../../i18n";
import { ConnectorEditor } from "./Editor";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
vi.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ can: () => true }) }));

it("keeps what is being written when a colleague changed the source, and takes the colleague's values", async () => {
  const spec = { type: "sentinel", fields: [{ name: "workspace", kind: "text", required: true, options: [], default: null, max_length: 90 },
    { name: "secret", kind: "secret", required: true, options: [], default: null, max_length: 90 }], source_severities: ["High"], default_severity_map: { High: "high" } };
  let source = { id: "s1", type: "sentinel", name: "SRC", version: 1, enabled: true, settings: { workspace: "one" }, secrets_set: ["secret"], secret_hints: {},
    poll_interval_s: 60, min_severity: "low", severity_map: { High: "high" }, import_closed: false, initial_lookback_hours: 24, organization: { id: "o1", name: "Org" } };
  vi.spyOn(api, "get").mockImplementation(async (path: string) => (path === "/api/v1/connector-types" ? [spec]
    : path === "/api/v1/connectors/s1" ? source : { id: "o1", name: "Org" }) as never);
  const patch = vi.spyOn(api, "patch").mockImplementationOnce(async () => {
    source = { ...source, version: 2, settings: { workspace: "two" } }; // a colleague was first
    throw new ApiError(409, "version_conflict", "changed", null);
  }).mockImplementationOnce(async () => (source = { ...source, version: 3, name: "RENAMED" }) as never);
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  await act(async () => root.render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/organizations/o1/sources/s1"]}>
    <ToastProvider><Routes><Route path="/organizations/:orgId/sources/:id" element={<ConnectorEditor />} /></Routes></ToastProvider></MemoryRouter></QueryClientProvider>));
  await vi.waitFor(() => expect(host.querySelectorAll("input.mono").length).toBeGreaterThan(1));
  const [name, workspace] = [...host.querySelectorAll<HTMLInputElement>("input.mono[type=text], input.mono:not([type])")];
  const secret = host.querySelector<HTMLInputElement>("input[type=password]")!;
  const type = (el: HTMLInputElement, text: string) => act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, text);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  const submit = () => act(async () => { host.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  await type(name, "RENAMED");
  await type(secret, "new-secret");
  await submit();
  await vi.waitFor(() => expect(workspace.value).toBe("two"));
  expect([name.value, secret.value]).toEqual(["RENAMED", "new-secret"]);
  await submit();
  expect(patch.mock.calls[1][1]).toMatchObject({ version: 2, name: "RENAMED", settings: { workspace: "two", secret: "new-secret" } });
  await vi.waitFor(() => expect(secret.value).toBe("")); // a saved secret does not stay in the page
  act(() => root.unmount());
});
