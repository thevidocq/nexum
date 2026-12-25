import { afterEach, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { api } from "./client";

afterEach(() => vi.unstubAllGlobals());

it("sends the same write once while its answer is awaited, and again afterwards", async () => {
  const answer: (() => void)[] = [];
  const fetch = vi.fn(() => new Promise<Response>((done) => answer.push(() => done(new Response(JSON.stringify({ n: answer.length }))))));
  vi.stubGlobal("fetch", fetch);
  const first = api.post("/api/v1/alarms/a/reopen", { version: 1 });
  const second = api.post("/api/v1/alarms/a/reopen", { version: 1 });
  void api.post("/api/v1/alarms/a/reopen", { version: 2 });
  void api.post("/api/v1/alarms/b/reopen", { version: 1 });
  void api.get("/api/v1/alarms/a");
  void api.get("/api/v1/alarms/a");
  expect(fetch).toHaveBeenCalledTimes(5); // the double click once; other writes and the reads all
  answer.forEach((a) => a());
  expect(await second).toEqual(await first);
  void api.post("/api/v1/alarms/a/reopen", { version: 1 });
  expect(fetch).toHaveBeenCalledTimes(6);
});

it("says in words what a proxy answers in place of the API", async () => {
  const answer = async (status: number) => {
    vi.stubGlobal("fetch", async () => new Response("<html><h1>nginx</h1></html>", { status })); // no text of the status, as with HTTP/2
    return api.get("/api/v1/alarms").catch((e) => i18n.exists(`errors.${e.code}`) && i18n.t(`errors.${e.code}`));
  };
  expect(await answer(502)).toBe(i18n.t("errors.service_unavailable"));
  expect(await answer(413)).toBe(i18n.t("errors.http_error"));
});

it("sends a choice changed and changed back, even while the first one is on its way", () => {
  const fetch = vi.fn(() => new Promise<Response>(() => undefined));
  vi.stubGlobal("fetch", fetch);
  for (const theme of ["dark", "light", "dark", "dark"]) void api.patch("/api/v1/account", { theme });
  expect(fetch).toHaveBeenCalledTimes(3); // the last two are one double click
});
