import { PASSWORD_RULES } from "./password-policy";

/** Ids of the rules that `password` breaks. */
function broken(password: string): string[] {
  return PASSWORD_RULES.filter((rule) => !rule.test(password)).map((rule) => rule.id);
}

// Same cases as backend/tests/test_passwords.py: both sides must agree.
describe("PASSWORD_RULES", () => {
  it.each([
    ["Short-pw1", "length"],
    ["ALL-UPPER-CASE-1", "lower"],
    ["all-lower-case-1", "upper"],
    ["No-Digits-At-All", "digit"],
    ["NoSymbolAtAll123", "symbol"],
  ])("rejects %s for one rule only: %s", (password, rule) => {
    expect(broken(password)).toEqual([rule]);
  });

  it("accepts a password that follows every rule", () => {
    expect(broken("Test-password-1")).toEqual([]);
  });
});
