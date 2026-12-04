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

/** Shows the WireGuard configuration file of a client. */
@Component({
  selector: 'app-client-config-modal',
  templateUrl: './client-config-modal.component.html',
  styleUrls: ['../client-modal.css', './client-config-modal.component.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ClientConfigModalComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly clientsService = inject(ClientsService);

  readonly client = input.required<WireGuardClient>();
  /** The dialog is closed, by the user or because the file could not be loaded. */
  readonly closed = output<void>();
  readonly failed = output<ApiError>();

  protected readonly config = signal<string | null>(null);

  ngOnInit(): void {
    this.clientsService
      .getConfig(this.client().id, false)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: data => this.config.set(data.config),
        error: (err: ApiError) => {
          this.failed.emit(err);
          this.closed.emit();
        },
      });
  }
}
