// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { ToastProvider } from "../components/Feedback";
import "../i18n";
import { DataSettings } from "./DataSettings";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ me: { tenant_name: "Demo SOC" } }) }));

let root: Root;
const post = vi.spyOn(api, "post").mockResolvedValue({ alarms: 1, cases: 0 });
const inputs = (type: string) => [...document.querySelectorAll<HTMLInputElement>(`input[type=${type}]`)];
const click = (x: HTMLElement) => act(async () => x.click());
const write = (text: string) => act(async () => {
  const field = document.querySelector<HTMLInputElement>(".modal input")!;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(field, text);
  field.dispatchEvent(new Event("input", { bubbles: true }));
});
const remove = () => document.querySelector<HTMLButtonElement>(".panel .btn.danger")!;
const confirm = () => document.querySelector<HTMLButtonElement>(".modal .btn.danger")!;

beforeEach(async () => {
  post.mockClear();
  vi.spyOn(api, "get").mockResolvedValue([{ id: "a", name: "Banca", alarms: 7, cases: 2 }, { id: "b", name: "Energia", alarms: 5, cases: 1 }]);
  root = createRoot(document.body.appendChild(document.createElement("div")));
  await act(async () => root.render(<QueryClientProvider client={new QueryClient()}><ToastProvider><DataSettings /></ToastProvider></QueryClientProvider>));
  await vi.waitFor(() => expect(remove().disabled).toBe(false));
});
afterEach(() => { act(() => root.unmount()); document.body.innerHTML = ""; });

it("the whole tenant only after its name is written", async () => {
  await click(remove());
  expect(confirm().disabled).toBe(true);
  await write("Demo");
  expect(confirm().disabled).toBe(true);
  await write("demo soc");
  await click(confirm());
  expect(post).toHaveBeenCalledWith("/api/v1/settings/data/purge", { organization_ids: null, alarms: true });
});

it("some organizations, none chosen deletes nothing, cases only", async () => {
  await click(inputs("radio")[1]);
  expect(remove().disabled).toBe(true); // never the whole tenant for want of a choice
  await click(inputs("checkbox")[1]);
  await click(inputs("checkbox")[2]); // alarms off: the cases can be chosen on their own
  await click(remove());
  await write("Demo SOC");
  await click(confirm());
  expect(post).toHaveBeenCalledWith("/api/v1/settings/data/purge", { organization_ids: ["b"], alarms: false });
});
