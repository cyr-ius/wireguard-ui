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
import {
  disabled,
  email,
  form,
  FormField,
  FormRoot,
  max,
  min,
  required,
  SchemaPath,
} from '@angular/forms/signals';
import { firstValueFrom } from 'rxjs';
import { ErrorField } from '../../core/applets/error-field.component';
import { FormExtraFields } from '../../core/applets/form-extra-fields.component';
import { ApiError } from '../../core/models/api-error.model';
import { SmtpSettings, SmtpSettingsUpdate } from '../../core/models/api.models';
import { SmtpService } from '../../core/services/api.service';
import { EnvLockComponent } from '../../shared/components/env-lock/env-lock.component';
import { SmtpTestModalComponent } from './smtp-test-modal/smtp-test-modal.component';

@Component({
  selector: 'app-smtp',
  imports: [
    FormRoot,
    FormField,
    FormExtraFields,
    ErrorField,
    EnvLockComponent,
    SmtpTestModalComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './smtp.component.html',
  styleUrls: ['./smtp.component.css'],
})
export class SmtpComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly smtpService = inject(SmtpService);

  readonly loading = signal(true);
  readonly resetting = signal(false);
  readonly error = signal<ApiError | null>(null);
  readonly successMessage = signal<string | null>(null);
  /** Field → environment variable that sets it: those fields are read-only. */
  readonly locked = signal<Record<string, string>>({});
  /** A password is saved: a blank field keeps it. */
  readonly passwordSet = signal(false);
  readonly showTestModal = signal(false);
  readonly previewFrom = computed(
    () => this.smtpSignal().smtp_from || this.smtpSignal().smtp_username || 'sender@example.com'
  );
  readonly previewFromName = computed(
    () => this.smtpSignal().smtp_from_name || this.smtpInit.smtp_from_name
  );

  private readonly smtpInit = {
    smtp_server: '',
    smtp_port: 587,
    smtp_username: '',
    smtp_password: '',
    smtp_from: 'no-reply@wg.ui',
    smtp_from_name: 'WireGuard UI',
    smtp_tls: true,
    smtp_ssl: false,
    smtp_verify: true,
    default_email_language: 'en',
  };

  readonly smtpSignal = signal({ ...this.smtpInit });
  readonly smtpForm = form(
    this.smtpSignal,
    p => {
      const lockedBy = (path: SchemaPath<unknown>, name: string) =>
        disabled(path, () => this.locked()[name] ?? false);
      lockedBy(p.smtp_server, 'smtp_server');
      lockedBy(p.smtp_port, 'smtp_port');
      lockedBy(p.smtp_username, 'smtp_username');
      lockedBy(p.smtp_password, 'smtp_password');
      lockedBy(p.smtp_from, 'smtp_from');
      lockedBy(p.smtp_tls, 'smtp_tls');
      lockedBy(p.smtp_ssl, 'smtp_ssl');
      required(p.smtp_server, { message: 'SMTP server is required' });
      required(p.smtp_port, { message: 'SMTP port is required' });
      required(p.smtp_from_name, { message: 'Mail From Name is required' });
      required(p.smtp_from, { message: 'Mail From is required' });
      min(p.smtp_port, 1, { message: 'SMTP port must be at least 1' });
      max(p.smtp_port, 65535, { message: 'SMTP port must be at most 65535' });
      email(p.smtp_from, { message: 'Mail From must be a valid email address' });
    },
    {
      submission: {
        action: async () => this.onSubmit(),
      },
    }
  );

  ngOnInit(): void {
    this.loadSmtp();
  }

  loadSmtp(): void {
    this.loading.set(true);
    this.error.set(null);

    this.smtpService
      .get()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (smtp: SmtpSettings) => {
          this.applySmtpSettings(smtp);
          this.loading.set(false);
        },
        error: err => {
          if (err.status !== 404) {
            const msg = this.extractErrorMessage(
              (err as ApiError).message,
              'Failed to load mail configuration'
            );
            this.error.set({ code: 'smtp', message: msg } as ApiError);
          } else {
            this.smtpSignal.set({ ...this.smtpInit });
          }
          this.loading.set(false);
        },
      });
  }

  async onSubmit(): Promise<void> {
    this.error.set(null);
    this.successMessage.set(null);

    try {
      const saved = await firstValueFrom(this.smtpService.update(this.buildPayload()));
      this.applySmtpSettings(saved);
      this.successMessage.set('Mail settings saved successfully');
      setTimeout(() => this.successMessage.set(null), 4000);
    } catch (err: unknown) {
      const msg = this.extractErrorMessage(
        (err as ApiError).message,
        'Failed to save mail settings'
      );
      this.error.set({ code: 'smtp', message: msg } as ApiError);
      return;
    }
  }

  resetConfig(): void {
    if (this.resetting()) return;

    this.resetting.set(true);
    this.successMessage.set(null);
    this.error.set(null);

    this.smtpService
      .reset()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (smtp: SmtpSettings) => {
          this.resetting.set(false);
          this.applySmtpSettings(smtp);
          this.successMessage.set('Mail settings reset successfully');
          setTimeout(() => this.successMessage.set(null), 4000);
        },
        error: err => {
          this.resetting.set(false);
          const msg = this.extractErrorMessage(
            (err as ApiError).message,
            'Failed to reset mail settings'
          );
          this.error.set({ code: 'smtp', message: msg } as ApiError);
        },
      });
  }

  openTestModal(): void {
    this.error.set(null);
    this.showTestModal.set(true);
  }

  testSent(recipient: string): void {
    this.successMessage.set(`Test email queued for ${recipient}`);
    setTimeout(() => this.successMessage.set(null), 4000);
  }

  testFailed(err: unknown): void {
    const msg = this.extractErrorMessage((err as ApiError).message, 'Failed to send test email');
    this.error.set({ code: 'smtp', message: msg } as ApiError);
  }

  onSslToggle(event: Event): void {
    const checked = (event.target as HTMLInputElement).checked;
    this.smtpSignal.update(smtp => {
      const newSsl = checked;
      const newTls = checked ? false : smtp.smtp_tls;
      const newPort = this.locked()['smtp_port']
        ? smtp.smtp_port
        : newSsl
          ? 465
          : newTls
            ? 587
            : 25;
      return { ...smtp, smtp_ssl: newSsl, smtp_tls: newTls, smtp_port: newPort };
    });
  }

  onStartTlsToggle(event: Event): void {
    const checked = (event.target as HTMLInputElement).checked;
    this.smtpSignal.update(smtp => {
      const newTls = checked;
      const newSsl = checked ? false : smtp.smtp_ssl;
      const newPort = this.locked()['smtp_port']
        ? smtp.smtp_port
        : newTls
          ? 587
          : newSsl
            ? 465
            : 25;
      return { ...smtp, smtp_tls: newTls, smtp_ssl: newSsl, smtp_port: newPort };
    });
  }

  private buildPayload(): SmtpSettingsUpdate {
    const smtp = this.smtpSignal();
    return {
      smtp_server: (smtp.smtp_server ?? '').trim(),
      smtp_port: smtp.smtp_port,
      smtp_username: (smtp.smtp_username ?? '').trim() || null,
      smtp_password: (smtp.smtp_password ?? '').trim() || null,
      smtp_from: (smtp.smtp_from ?? '').trim() || null,
      smtp_from_name: (smtp.smtp_from_name ?? '').trim() || this.smtpInit.smtp_from_name,
      smtp_tls: smtp.smtp_tls,
      smtp_ssl: smtp.smtp_ssl,
      smtp_verify: smtp.smtp_verify,
      default_email_language: smtp.default_email_language,
    };
  }

  private applySmtpSettings(smtp: SmtpSettings): void {
    this.smtpSignal.set({
      ...this.smtpInit,
      smtp_server: smtp.smtp_server ?? '',
      smtp_port: smtp.smtp_port ?? this.smtpInit.smtp_port,
      smtp_username: smtp.smtp_username ?? '',
      smtp_from: smtp.smtp_from ?? '',
      smtp_from_name: smtp.smtp_from_name ?? this.smtpInit.smtp_from_name,
      smtp_tls: smtp.smtp_tls,
      smtp_ssl: smtp.smtp_ssl,
      smtp_verify: smtp.smtp_verify,
      default_email_language: smtp.default_email_language,
    });
    this.locked.set(smtp.locked ?? {});
    this.passwordSet.set(smtp.smtp_password_set);
  }

  private extractErrorMessage(err: unknown, fallback: string): string {
    const httpErr = err as
      { error?: { detail?: string | string[] | { msg?: string }[] } } | undefined;

    const detail = httpErr?.error?.detail;

    if (typeof detail === 'string' && detail.trim()) {
      return detail;
    }

    if (Array.isArray(detail) && detail.length > 0) {
      return detail
        .map(item => {
          if (typeof item === 'string') return item;
          return item?.msg ?? 'Validation error';
        })
        .join(' ');
    }

    return fallback;
  }
}
