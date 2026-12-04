import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  input,
  OnInit,
  output,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ErrorField } from '../../../core/applets/error-field.component';
import { ApiError } from '../../../core/models/api-error.model';
import { WireGuardClient } from '../../../core/models/api.models';
import { ClientsService } from '../../../core/services/api.service';
import { EMAIL_LANGUAGES } from '../email-languages';

/** Sends the configuration of a client by email, in the language chosen. */
@Component({
  selector: 'app-client-email-modal',
  imports: [ErrorField],
  templateUrl: './client-email-modal.component.html',
  styleUrls: ['../client-modal.css', './client-email-modal.component.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ClientEmailModalComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly clientsService = inject(ClientsService);

  readonly client = input.required<WireGuardClient>();
  /** Language selected when the dialog opens. */
  readonly defaultLanguage = input('en');
  readonly closed = output<void>();

  protected readonly languages = EMAIL_LANGUAGES;
  protected readonly language = signal('en');
  protected readonly sending = signal(false);
  protected readonly success = signal<string | null>(null);
  protected readonly error = signal<ApiError | null>(null);

  ngOnInit(): void {
    this.language.set(this.defaultLanguage());
  }

  protected send(): void {
    if (this.sending()) return;
    const client = this.client();
    this.sending.set(true);
    this.success.set(null);
    this.error.set(null);

    this.clientsService
      .sendEmail(client.id, this.language())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          this.sending.set(false);
          this.success.set(`Email successfully sent to ${client.email}`);
          setTimeout(() => this.closed.emit(), 2500);
        },
        error: (err: ApiError) => {
          this.sending.set(false);
          this.error.set(err ?? 'Failed to send email. Check SMTP configuration.');
        },
      });
  }
}
