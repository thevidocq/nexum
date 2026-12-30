import { expect, it } from "vitest";
import { automaticReplyLimit, highestReplyLimit } from "./replyLimit";

it("the automatic limit follows the context window up to 32,000 tokens", () => {
  expect([1_048_576, 128_000, 32_000].map(automaticReplyLimit)).toEqual([32_000, 32_000, 8_000]);
  expect(highestReplyLimit(32_000)).toBe(16_000);
});
