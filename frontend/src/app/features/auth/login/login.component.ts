/**
 * Login page component.
 * Uses Angular signal-based forms (FormGroup from @angular/forms with signals).
 */

import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  OnInit,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { form, FormField, FormRoot, minLength, required } from '@angular/forms/signals';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ErrorField } from '../../../core/applets/error-field.component';
import { FormExtraFields } from '../../../core/applets/form-extra-fields.component';
import { ApiError } from '../../../core/models/api-error.model';
import { OidcPublicConfig } from '../../../core/models/api.models';
import { OidcService } from '../../../core/services/api.service';
import { AuthService } from '../../../core/services/auth.service';
import { ThemeMode, ThemeService } from '../../../core/services/theme.service';

@Component({
  selector: 'app-login',
  changeDetection: ChangeDetectionStrategy.OnPush,
  standalone: true,
  imports: [FormRoot, FormField, FormExtraFields, ErrorField],
  templateUrl: './login.component.html',
  styleUrl: './login.component.css',
})
export class LoginComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly auth = inject(AuthService);
  private readonly oidc = inject(OidcService);
  readonly theme = inject(ThemeService);
  private readonly router = inject(Router);

  readonly isLoading = signal(false);
  readonly isOidcLoading = signal(false);
  readonly error = signal<ApiError | null>(null);
  readonly oidcConfig = signal<OidcPublicConfig | null>(null);
  readonly isOidcOnly = signal(false);

  private readonly loginInit = {
    username: '',
    password: '',
  };
  readonly loginModel = signal({ ...this.loginInit });
  readonly loginForm = form(
    this.loginModel,
    f => {
      required(f.username, { message: 'Username is required' });
      required(f.password, { message: 'Password is required' });
      minLength(f.username, 3, { message: 'Username must be at least 3 characters' });
      minLength(f.password, 1, { message: 'Password must be at least 1 character' });
    },
    {
      submission: {
        action: async () => this.onSubmit(),
      },
    }
  );

  ngOnInit(): void {
    this.oidc
      .getPublicConfig()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: config => {
          this.oidcConfig.set(config);
          this.isOidcOnly.set(config.oidc_only === true);
        },
        error: () => {
          this.oidcConfig.set(null);
          this.isOidcOnly.set(false);
        },
      });
  }

  async onSubmit(): Promise<void> {
    this.isLoading.set(true);
    this.error.set(null);

    const formData = this.loginModel();

    try {
      await firstValueFrom(this.auth.login(formData.username, formData.password));
      this.router.navigate(['/']);
    } catch (err: unknown) {
      this.error.set({
        code: 'login',
        message:
          (err as ApiError).code === 'UNAUTHORIZED'
            ? 'Invalid username or password'
            : 'Connection error. Please try again.',
      } as ApiError);
      this.isLoading.set(false);
    }
  }

  startOidcLogin(): void {
    const config = this.oidcConfig();
    if (!config || !config.enabled || !config.authorization_endpoint) {
      return;
    }

    this.isOidcLoading.set(true);
    this.error.set(null);
    // The backend builds the URL and keeps state, nonce and PKCE verifier in an
    // HttpOnly cookie, checked when the IdP redirects back to the callback.
    this.oidc
      .authorize()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: ({ authorization_url }) => {
          window.location.href = authorization_url;
        },
        error: err => {
          this.error.set(err as ApiError);
          this.isOidcLoading.set(false);
        },
      });
  }

  changeThemeMode(value: string): void {
    if (value === 'auto' || value === 'light' || value === 'dark') {
      this.theme.setMode(value as ThemeMode);
    }
  }
}
