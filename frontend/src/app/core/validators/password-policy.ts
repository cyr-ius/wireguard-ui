import { SchemaPath, validate } from "@angular/forms/signals";

/** Password policy of the backend (`services/passwords.py`), mirrored for the user's comfort. */
export const PASSWORD_MIN_LENGTH = 12;

export interface PasswordRule {
  readonly id: string;
  readonly label: string;
  readonly test: (password: string) => boolean;
}

export const PASSWORD_RULES: readonly PasswordRule[] = [
  {
    id: "length",
    label: `At least ${PASSWORD_MIN_LENGTH} characters`,
    test: (p) => p.length >= PASSWORD_MIN_LENGTH,
  },
  { id: "lower", label: "A lowercase letter", test: (p) => /\p{Ll}/u.test(p) },
  { id: "upper", label: "An uppercase letter", test: (p) => /\p{Lu}/u.test(p) },
  { id: "digit", label: "A digit", test: (p) => /\p{N}/u.test(p) },
  { id: "symbol", label: "A non-alphanumeric character", test: (p) => /[^\p{L}\p{N}]/u.test(p) },
];

/** Reject a non-empty password that breaks a rule; the API validates it again. */
export function passwordPolicy(path: SchemaPath<string>): void {
  validate(path, ({ value }) => {
    const password = value();
    if (!password || PASSWORD_RULES.every((rule) => rule.test(password))) {
      return null;
    }
    return { kind: "passwordPolicy", message: "The password does not meet the policy" };
  });
}
