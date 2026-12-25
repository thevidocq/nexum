// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { api, ApiError } from "../../api/client";
import type { Organization } from "../../api/types";
import { ToastProvider } from "../../components/Feedback";
import "../../i18n";
import { OrganizationForm } from "./Form";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

it("saves on the version the form started from, and reads the organization again when it changed meanwhile", async () => {
  const org = (version: number, description: string) =>
    ({ id: "o1", name: "Bank", code: "BO", description, active: true, version }) as unknown as Organization;
  const patch = vi.spyOn(api, "patch").mockRejectedValue(new ApiError(409, "version_conflict", "changed", null));
  const qc = new QueryClient();
  const read = vi.spyOn(qc, "invalidateQueries");
  const root = createRoot(document.body.appendChild(document.createElement("div")));
  const show = (o: Organization) => act(async () => root.render(
    <QueryClientProvider client={qc}><MemoryRouter><ToastProvider><OrganizationForm organization={o} onClose={() => undefined} /></ToastProvider></MemoryRouter></QueryClientProvider>));
  await show(org(1, "first"));
  await show(org(2, "a colleague's")); // the page behind the form is read again (back from another window)
  await act(async () => { document.getElementById("organization-form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  await vi.waitFor(() => expect(patch).toHaveBeenCalled());
  expect(patch.mock.calls[0][1]).toMatchObject({ version: 1, description: "first" });
  await vi.waitFor(() => expect(read).toHaveBeenCalledWith({ queryKey: ["organization", "o1"] }));
  act(() => root.unmount());
});
