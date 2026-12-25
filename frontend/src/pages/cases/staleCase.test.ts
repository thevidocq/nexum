import type { QueryClient } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { ApiError } from "../../api/client";
import { staleCase } from "./staleCase";

it("reads the case again when it changed or is gone, not for another error", () => {
  const read = (status: number) => {
    const invalidateQueries = vi.fn();
    staleCase({ invalidateQueries } as unknown as QueryClient, new ApiError(status, "x", "x", null), "c1");
    return invalidateQueries.mock.calls.length > 0;
  };
  expect([read(409), read(404), read(503)]).toEqual([true, true, false]);
});
