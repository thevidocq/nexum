import { expect, it } from "vitest";
import i18n from "./index";

it("says whole millions in Italian", () => {
  const t = i18n.getFixedT("it");
  expect(t("guardrails.unit.tokens", { count: 1_000_000, n: "1.000.000" })).toBe("1.000.000 token");
  expect(t("guardrails.unit.tokens", { count: 1_500_000, n: "1.500.000" })).toBe("1.500.000 token");
});
