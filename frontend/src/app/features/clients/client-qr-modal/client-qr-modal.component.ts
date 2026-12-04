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
import { ApiError } from '../../../core/models/api-error.model';
import { WireGuardClient } from '../../../core/models/api.models';
import { ClientsService } from '../../../core/services/api.service';
import { DownloadService } from '../../../core/services/download.service';

/** Shows the QR code of a client configuration, to scan from the mobile app. */
@Component({
  selector: 'app-client-qr-modal',
  templateUrl: './client-qr-modal.component.html',
  styleUrls: ['../client-modal.css', './client-qr-modal.component.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ClientQrModalComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly clientsService = inject(ClientsService);
  private readonly download = inject(DownloadService);

  readonly client = input.required<WireGuardClient>();
  /** The dialog is closed, by the user or because the code could not be made. */
  readonly closed = output<void>();
  readonly failed = output<ApiError>();

  protected readonly qrCode = signal<string | null>(null);
  protected readonly loading = signal(true);

  ngOnInit(): void {
    this.clientsService
      .getConfig(this.client().id, true)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: data => {
          this.qrCode.set(data.qr_code_base64 ?? null);
          this.loading.set(false);
        },
        error: (err: ApiError) => {
          this.failed.emit(err);
          this.closed.emit();
        },
      });
  }

  protected save(): void {
    const qr = this.qrCode();
    if (qr) {
      this.download.saveUrl(`data:image/png;base64,${qr}`, `${this.client().name}-qrcode.png`);
    }
  }
}
