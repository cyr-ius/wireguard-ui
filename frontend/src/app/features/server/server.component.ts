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
  form,
  FormField,
  FormRoot,
  max,
  min,
  pattern,
  readonly,
  required,
} from '@angular/forms/signals';
import { firstValueFrom } from 'rxjs';
import { ErrorField } from '../../core/applets/error-field.component';
import { FormExtraFields } from '../../core/applets/form-extra-fields.component';
import { ApiError } from '../../core/models/api-error.model';
import { ApiService, ServerService } from '../../core/services/api.service';

const SINGLE_LINE = /^[^\r\n]*$/;

@Component({
  selector: 'app-server',
  imports: [FormRoot, FormField, FormExtraFields, ErrorField],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './server.component.html',
  styleUrls: ['./server.component.css'],
})
export class ServerComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly serverService = inject(ServerService);
  private readonly apiService = inject(ApiService);

  readonly loading = signal(true);
  readonly applying = signal(false);
  readonly resetting = signal(false);
  readonly serviceActionLoading = signal<'start' | 'stop' | 'restart' | null>(null);
  readonly error = signal<ApiError | null>(null);
  readonly successMessage = signal<string | null>(null);
  readonly showPrivateKey = signal(false);
  readonly status = signal(false);
  /** Public key of the saved pair: its private key is kept when the field is blank. */
  private readonly savedPublicKey = signal<string | null>(null);

  private readonly serverInit = {
    address: '192.168.1.0/24',
    listen_port: 51820,
    private_key: '',
    public_key: '',
    postup:
      "EXT_IF=$(ip route show default | awk '/default/ {print $5; exit}'); iptables -A FORWARD -i wg0 -o $EXT_IF -j ACCEPT; iptables -A FORWARD -i $EXT_IF -o wg0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT; iptables -t nat -A POSTROUTING -o $EXT_IF -j MASQUERADE",
    postdown:
      "EXT_IF=$(ip route show default | awk '/default/ {print $5; exit}'); iptables -D FORWARD -i wg0 -o $EXT_IF -j ACCEPT; iptables -D FORWARD -i $EXT_IF -o wg0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT; iptables -t nat -D POSTROUTING -o $EXT_IF -j MASQUERADE",
  };
  readonly serverModel = signal({ ...this.serverInit });
  readonly serverForm = form(
    this.serverModel,
    p => {
      required(p.address, { message: 'Address is required' });
      required(p.listen_port, { message: 'Listen port is required' });
      min(p.listen_port, 1, { message: 'Listen port must be at least 1' });
      max(p.listen_port, 65535, {
        message: 'Listen port must be at most 65535',
      });
      required(p.private_key, {
        message: 'Private key is required',
        when: () => !this.privateKeyKept(),
      });
      required(p.public_key, { message: 'Public key is required' });
      readonly(p.public_key);
      // wg0.conf takes one line per directive: chain commands with ";".
      const oneLine = { message: 'Write the commands on one line, separated by ";"' };
      pattern(p.postup, SINGLE_LINE, oneLine);
      pattern(p.postdown, SINGLE_LINE, oneLine);
    },
    {
      submission: {
        action: async () => this.submitToServer(),
      },
    }
  );

  /** A blank private key keeps the saved one, which the API never returns. */
  readonly privateKeyKept = computed(
    () => this.savedPublicKey() !== null && this.serverModel().public_key === this.savedPublicKey()
  );

  ngOnInit(): void {
    this.loadServer();
    this.getStatus();
  }

  getStatus(): void {
    this.apiService
      .getStatus()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: status => this.status.set(status.is_running === true),
        error: err => this.error.set((err as ApiError) ?? 'Failed to get service status'),
      });
  }

  loadServer(): void {
    this.loading.set(true);
    this.serverService
      .get()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: server => {
          this.savedPublicKey.set(server.private_key_set ? server.public_key : null);
          this.serverModel.set({
            address: server.address,
            listen_port: server.listen_port,
            private_key: '',
            public_key: server.public_key,
            postup: server.postup ?? '',
            postdown: server.postdown ?? '',
          });
          this.loading.set(false);
        },
        error: (err: ApiError) => {
          // No server configured yet: start from the defaults.
          if (err.code !== 'NOT_FOUND') {
            this.error.set((err as ApiError) ?? 'Failed to load server configuration');
          } else {
            this.serverForm().reset({ ...this.serverInit });
          }
          this.loading.set(false);
        },
      });
  }

  generateKeypair(): void {
    this.serverService
      .generateKeypair()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: keys => {
          this.serverForm.private_key().value.set(keys.private_key);
          this.serverForm.public_key().value.set(keys.public_key);
        },
        error: err => this.error.set((err as ApiError) ?? 'Failed to generate keys'),
      });
  }

  async resetServerConfig(): Promise<void> {
    if (this.resetting()) return;

    this.resetting.set(true);
    this.error.set(null);
    this.successMessage.set(null);

    // The key pair is kept: new keys would cut off every client.
    this.serverForm().reset({ ...this.serverInit, public_key: this.savedPublicKey() ?? '' });

    try {
      await firstValueFrom(this.serverService.upsert(this.serverForm().value()));
      this.resetting.set(false);
      this.successMessage.set('Server configuration reset successfully');
      setTimeout(() => this.successMessage.set(null), 4000);
    } catch (err: unknown) {
      this.resetting.set(false);
      this.error.set((err as ApiError) ?? 'Failed to reset configuration');
    }
  }

  async applyConfig(): Promise<void> {
    this.applying.set(true);
    this.error.set(null);

    try {
      await firstValueFrom(this.serverService.applyConfig());
      this.applying.set(false);
      this.successMessage.set('Configuration applied and WireGuard restarted');
      setTimeout(() => this.successMessage.set(null), 4000);
    } catch (err: unknown) {
      this.applying.set(false);
      this.error.set((err as ApiError) ?? 'Failed to apply configuration');
    } finally {
      this.getStatus();
    }
  }

  controlService(action: 'start' | 'stop' | 'restart'): void {
    if (this.serviceActionLoading()) return;

    this.serviceActionLoading.set(action);
    this.error.set(null);
    this.successMessage.set(null);

    this.serverService
      .controlService(action)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          const pastTense: Record<'start' | 'stop' | 'restart', string> = {
            start: 'started',
            stop: 'stopped',
            restart: 'restarted',
          };
          this.successMessage.set(`Service ${pastTense[action]} successfully`);
        },
        error: (err: unknown) => {
          this.error.set((err as ApiError) ?? `Failed to ${action} service`);
          this.serviceActionLoading.set(null);
        },
        complete: () => {
          (this.serviceActionLoading.set(null), this.getStatus());
        },
      });
  }

  async submitToServer(): Promise<void> {
    this.error.set(null);
    this.successMessage.set(null);

    try {
      const server = await firstValueFrom(this.serverService.upsert(this.serverModel()));
      this.savedPublicKey.set(server.public_key);
      this.serverForm.private_key().value.set('');
      this.successMessage.set('Server configuration saved successfully');
      setTimeout(() => this.successMessage.set(null), 4000);
    } catch (err: unknown) {
      this.error.set((err as ApiError) ?? 'Failed to save configuration');
    }
  }
}
