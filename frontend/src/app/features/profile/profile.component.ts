import { DatePipe } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  inject,
  OnInit,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { form, FormField, FormRoot, required, validate } from '@angular/forms/signals';
import { firstValueFrom } from 'rxjs';
import { FormExtraFields } from '../../core/applets/form-extra-fields.component';
import { ErrorField } from '../../core/applets/error-field.component';
import { ApiError } from '../../core/models/api-error.model';
import { passwordPolicy } from '../../core/validators/password-policy';
import { Pat, PatDuration } from '../../core/models/api.models';
import { ApiService, PatService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { ThemeService } from '../../core/services/theme.service';
import { PasswordPolicyComponent } from '../../shared/components/password-policy/password-policy.component';

@Component({
  selector: 'app-profile',
  imports: [FormRoot, FormField, FormExtraFields, ErrorField, DatePipe, PasswordPolicyComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './profile.component.html',
  styleUrls: ['./profile.component.css'],
})
export class ProfileComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly api = inject(ApiService);
  private readonly patService = inject(PatService);
  private readonly authService = inject(AuthService);
  private readonly theme = inject(ThemeService);

  readonly error = signal<ApiError | null>(null);
  readonly successMessage = signal<string | null>(null);

  readonly themeMode = this.theme.mode;
  readonly username = computed(() => this.authService.username());
  readonly role = computed(() => (this.authService.isAdmin() ? 'Administrator' : 'User'));
  readonly isOidc = computed(() => this.authService.isOidc());
  readonly mustChangePassword = computed(() => this.authService.mustChangePassword());

  // ── Personal Access Tokens ───────────────────────────────────────────────

  readonly apiKeysEnabled = signal(false);
  readonly tokens = signal<Pat[]>([]);
  readonly tokensError = signal<ApiError | null>(null);
  readonly showCreateModal = signal(false);
  readonly newTokenName = signal('');
  readonly newTokenDuration = signal<PatDuration>('30d');
  readonly createdToken = signal<string | null>(null);
  readonly revokeTarget = signal<Pat | null>(null);

  ngOnInit(): void {
    this.api
      .getAppConfig()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: config => {
          this.apiKeysEnabled.set(config.api_keys_enabled);
          // The API refuses token calls until the password is changed.
          if (config.api_keys_enabled && !this.mustChangePassword()) {
            this.loadTokens();
          }
        },
        error: () => this.apiKeysEnabled.set(false),
      });
  }

  changeTheme(mode: string): void {
    if (mode === 'auto' || mode === 'light' || mode === 'dark') {
      this.theme.setMode(mode);
    }
  }

  loadTokens(): void {
    this.patService
      .list()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: tokens => this.tokens.set(tokens),
        error: err =>
          this.tokensError.set(
            (err as ApiError) ?? { code: 'UNKNOWN', message: 'Failed to load tokens' }
          ),
      });
  }

  openCreateTokenModal(): void {
    this.newTokenName.set('');
    this.newTokenDuration.set('30d');
    this.tokensError.set(null);
    this.showCreateModal.set(true);
  }

  closeCreateTokenModal(): void {
    this.showCreateModal.set(false);
  }

  async createToken(): Promise<void> {
    this.tokensError.set(null);
    const name = this.newTokenName().trim();
    if (!name) {
      this.tokensError.set({ code: 'REQUIRED', message: 'Token name is required' });
      return;
    }
    try {
      const result = await firstValueFrom(
        this.patService.create({ name, duration: this.newTokenDuration() })
      );
      this.showCreateModal.set(false);
      this.createdToken.set(result.token);
      this.loadTokens();
    } catch (err: unknown) {
      this.tokensError.set(
        (err as ApiError) ?? { code: 'UNKNOWN', message: 'Failed to create token' }
      );
    }
  }

  dismissCreatedToken(): void {
    this.createdToken.set(null);
  }

  confirmRevokeToken(): void {
    const target = this.revokeTarget();
    if (!target) return;
    this.patService
      .revoke(target.id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          this.revokeTarget.set(null);
          this.loadTokens();
        },
        error: (err: unknown) =>
          this.tokensError.set(
            (err as ApiError) ?? { code: 'UNKNOWN', message: 'Failed to revoke token' }
          ),
      });
  }

  private readonly formInit = {
    current_password: '',
    new_password: '',
    confirm_password: '',
  };
  readonly passwordModel = signal({ ...this.formInit });
  readonly passwordForm = form(
    this.passwordModel,
    p => {
      required(p.current_password, { message: 'Current password is required' });
      required(p.new_password, { message: 'New password is required' });
      passwordPolicy(p.new_password);
      required(p.confirm_password, { message: 'Please confirm the new password' });
      validate(p.confirm_password, ({ value, valueOf }) =>
        value() && value() !== valueOf(p.new_password)
          ? { kind: 'mismatch', message: 'New password and confirmation do not match' }
          : null
      );
    },
    {
      submission: {
        action: async () => this.changePassword(),
      },
    }
  );

  async changePassword(): Promise<void> {
    this.error.set(null);
    this.successMessage.set(null);

    const { current_password, new_password } = this.passwordModel();

    try {
      await firstValueFrom(this.api.changePassword(current_password, new_password));
      this.passwordForm().reset({ ...this.formInit });
      const wasForced = this.mustChangePassword();
      this.authService.passwordChanged();
      if (wasForced && this.apiKeysEnabled()) {
        this.loadTokens();
      }
      this.successMessage.set('Password changed successfully');
      setTimeout(() => this.successMessage.set(null), 4000);
    } catch (err: unknown) {
      this.error.set(
        (err as ApiError) ?? { code: 'UNKNOWN', message: 'Failed to change password' }
      );
    }
  }
}
