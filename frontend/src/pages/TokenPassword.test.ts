import { describe, expect, it } from "vitest";
import { passwordProblems } from "./TokenPassword";

// Mirrors backend/app/core/security.py password_problem.
describe("passwordProblems", () => {
  it("accepts a password that meets the policy", () => {
    expect(passwordProblems("Valid-Password-1")).toEqual([]);
  });
  it("reports every broken rule", () => {
    expect(passwordProblems("short")).toEqual(["password.rule_length", "password.rule_case", "password.rule_digit"]);
    expect(passwordProblems("alllowercase123")).toEqual(["password.rule_case"]);
    expect(passwordProblems("NoDigitsHereAtAll")).toEqual(["password.rule_digit"]);
  });
});
