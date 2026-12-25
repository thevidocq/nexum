import { afterEach, expect, it, vi } from "vitest";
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
