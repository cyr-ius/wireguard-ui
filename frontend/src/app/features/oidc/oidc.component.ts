import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  OnInit,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import {
  disabled,
  form,
  FormField,
  FormRoot,
  maxLength,
  required,
  SchemaPath,
} from '@angular/forms/signals';
import { firstValueFrom } from 'rxjs';
import { ErrorField } from '../../core/applets/error-field.component';
import { FormExtraFields } from '../../core/applets/form-extra-fields.component';
import { ApiError } from '../../core/models/api-error.model';
import { OidcAdminSettings, OidcAdminSettingsResponse } from '../../core/models/api.models';
import { OidcService } from '../../core/services/api.service';
import { EnvLockComponent } from '../../shared/components/env-lock/env-lock.component';

@Component({
  selector: 'app-oidc',
  standalone: true,
  imports: [FormRoot, FormField, FormExtraFields, ErrorField, EnvLockComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './oidc.component.html',
  styleUrl: './oidc.component.css',
})
export class OidcComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly oidc = inject(OidcService);

  readonly loading = signal(true);
  readonly resetting = signal(false);
  readonly error = signal<ApiError | null>(null);
  readonly successMessage = signal<string | null>(null);
  /** Field → environment variable that sets it: those fields are read-only. */
  readonly locked = signal<Record<string, string>>({});
  /** A client secret is saved: a blank field keeps it. */
  readonly secretSet = signal(false);

  private readonly oidcInit: OidcAdminSettings = {
    enabled: false,
    oidc_only: false,
    issuer: '',
    client_id: '',
    client_secret: '',
    redirect_uri: '',
    post_logout_redirect_uri: '',
    response_type: 'code',
    scope: 'openid profile email',
  };

  readonly oidcSignal = signal<OidcAdminSettings>({ ...this.oidcInit });
  readonly oidcForm = form(
    this.oidcSignal,
    p => {
      const lockedBy = (name: keyof OidcAdminSettings, path: SchemaPath<unknown>) =>
        disabled(path, () => this.locked()[name] ?? false);
      lockedBy('enabled', p.enabled);
      lockedBy('oidc_only', p.oidc_only);
      lockedBy('issuer', p.issuer);
      lockedBy('client_id', p.client_id);
      lockedBy('client_secret', p.client_secret);
      lockedBy('redirect_uri', p.redirect_uri);
      lockedBy('post_logout_redirect_uri', p.post_logout_redirect_uri);
      lockedBy('scope', p.scope);
      required(p.issuer, { message: 'The issuer is required' });
      required(p.client_id, { message: 'Client ID is required' });
      required(p.client_secret, {
        message: 'Client Secret is required',
        when: () => !this.secretSet(),
      });
      required(p.redirect_uri, { message: 'Redirect Uri is required' });
      required(p.response_type, { message: 'the response type is required' });
      required(p.scope, { message: 'Scope is required' });
      maxLength(p.issuer, 512);
      maxLength(p.client_id, 255);
      maxLength(p.client_secret, 512);
      maxLength(p.redirect_uri, 512);
      maxLength(p.post_logout_redirect_uri, 512);
      maxLength(p.response_type, 50);
      maxLength(p.scope, 255);
    },
    {
      submission: {
        action: async () => this.save(),
      },
    }
  );

  ngOnInit(): void {
    this.loadData();
  }

  loadData(): void {
    this.oidc
      .getAdminSettings()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: settings => {
          this.apply(settings);
          this.loading.set(false);
        },
        error: (err: ApiError) => {
          this.error.set((err as ApiError) ?? 'Failed to load OIDC settings');
          this.loading.set(false);
        },
      });
  }

  async save(): Promise<void> {
    this.successMessage.set(null);
    this.error.set(null);

    try {
      this.apply(await firstValueFrom(this.oidc.saveAdminSettings(this.oidcSignal())));
      this.successMessage.set('OIDC settings saved successfully');
      setTimeout(() => this.successMessage.set(null), 4000);
    } catch (err: unknown) {
      this.error.set((err as ApiError) ?? 'Failed to save OIDC settings');
    }
  }

  /** Show the settings in force; the secret field stays blank (blank keeps it). */
  private apply(settings: OidcAdminSettingsResponse): void {
    const { client_secret_set, locked, ...values } = settings;
    this.secretSet.set(client_secret_set);
    this.locked.set(locked ?? {});
    this.oidcSignal.set({ ...this.oidcInit, ...values, client_secret: '' });
  }

  async reset() {
    this.resetting.set(true);
    try {
      await firstValueFrom(this.oidc.resetAdminSettings());
      this.successMessage.set('OIDC settings reset successfully');
      setTimeout(() => this.successMessage.set(null), 4000);
      this.loadData();
    } catch (err: unknown) {
      this.error.set((err as ApiError) ?? 'Failed to reset OIDC settings');
    } finally {
      this.resetting.set(false);
    }
  }
}
