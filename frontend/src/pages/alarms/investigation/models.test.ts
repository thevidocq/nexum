import { describe, expect, it } from "vitest";
import { analysisModels, checkerModel } from "./models";

describe("the models of an analysis", () => {
  it("names each model once, and none for runs from before it was recorded", () => {
    const flash = { provider_name: "Flash", model: "mistral-5-flash" };
    expect(analysisModels([flash, flash, { provider_name: "Sonnet", model: "claude-sonnet-5-6" }]))
      .toEqual([{ provider: "Flash", model: "mistral-5-flash" }, { provider: "Sonnet", model: "claude-sonnet-5-6" }]);
    expect(analysisModels([{ provider_name: null, model: null } as never])).toEqual([]);
  });

  it("reads the checker, also when its name holds the separator", () => {
    expect(checkerModel({ judge: "ok", checker: "Check · EU · claude-sonnet-5-6" })).toEqual({ provider: "Check · EU", model: "claude-sonnet-5-6" });
  });

  it("names no checker that did not read the verdict", () => {
    expect(checkerModel({ judge: "unavailable", checker: "Sonnet · claude-sonnet-5-6" })).toBeNull();
    expect(checkerModel({ judge: "off", checker: null })).toBeNull();
    expect(checkerModel(undefined)).toBeNull();
  });
});
