import { describe, expect, it } from "vitest";
import { DEFAULT_SORT, nextSort } from "./SortHeader";

describe("nextSort", () => {
  it("sorts by the column clicked, then reverses it", () => {
    expect(nextSort(DEFAULT_SORT, "title")).toBe("title");
    expect(nextSort("title", "title")).toBe("-title");
    expect(nextSort("-title", "title")).toBe("title");
  });
  it("starts from the most severe", () => {
    expect(nextSort("title", "severity")).toBe("-severity");
    expect(nextSort(DEFAULT_SORT, "severity")).toBe("severity");
  });
});
