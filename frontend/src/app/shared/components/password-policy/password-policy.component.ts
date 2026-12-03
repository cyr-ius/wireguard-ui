import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { PASSWORD_RULES } from '../../../core/validators/password-policy';

type ConfirmationState = 'match' | 'mismatch' | null;

/** Live checklist of the password policy, with an optional confirmation indicator. */
@Component({
  selector: 'app-password-policy',
  templateUrl: './password-policy.component.html',
  styleUrl: './password-policy.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PasswordPolicyComponent {
  readonly password = input.required<string>();
  /** Value of the confirmation field; left unset, the indicator is hidden. */
  readonly confirmation = input<string | undefined>(undefined);

  protected readonly rules = computed(() =>
    PASSWORD_RULES.map(rule => ({
      id: rule.id,
      label: rule.label,
      met: rule.test(this.password()),
    }))
  );

  protected readonly confirmationState = computed<ConfirmationState>(() => {
    const confirmation = this.confirmation();
    if (!confirmation) {
      return null;
    }
    return confirmation === this.password() ? 'match' : 'mismatch';
  });
}
