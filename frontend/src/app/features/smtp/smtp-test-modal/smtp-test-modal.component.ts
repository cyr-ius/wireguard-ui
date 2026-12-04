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
import { SmtpService } from '../../../core/services/api.service';

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Previews the SMTP test email and sends it to the recipient chosen. */
@Component({
  selector: 'app-smtp-test-modal',
  templateUrl: './smtp-test-modal.component.html',
  styleUrl: './smtp-test-modal.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SmtpTestModalComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly smtpService = inject(SmtpService);

  readonly fromAddress = input.required<string>();
  readonly fromName = input.required<string>();
  /** Recipient proposed when the dialog opens. */
  readonly defaultRecipient = input('');
  /** The test email was queued for this recipient. */
  readonly sent = output<string>();
  /** The API refused or failed to send it. */
  readonly failed = output<unknown>();
  readonly closed = output<void>();

  protected readonly subject = 'WireGuard UI - SMTP Test Email';
  protected readonly recipient = signal('');
  protected readonly recipientError = signal<string | null>(null);
  protected readonly testing = signal(false);

  ngOnInit(): void {
    this.recipient.set(this.defaultRecipient());
  }

  protected setRecipient(value: string): void {
    this.recipient.set(value);
    this.recipientError.set(null);
  }

  protected close(): void {
    if (!this.testing()) this.closed.emit();
  }

  protected send(): void {
    const recipient = this.recipient().trim();
    if (!recipient) {
      this.recipientError.set('Recipient email is required.');
      return;
    }
    if (!EMAIL_REGEX.test(recipient)) {
      this.recipientError.set('Recipient email format is invalid.');
      return;
    }
    this.testing.set(true);
    this.smtpService
      .test(recipient)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          this.testing.set(false);
          this.sent.emit(recipient);
          this.closed.emit();
        },
        error: (err: unknown) => {
          this.testing.set(false);
          this.failed.emit(err);
        },
      });
  }
}
