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
import { RouterLink } from '@angular/router';
import { catchError, forkJoin, of } from 'rxjs';
import { ErrorField } from '../../core/applets/error-field.component';
import { ApiError } from '../../core/models/api-error.model';
import { PagerComponent } from '../../shared/components/pager/pager.component';
import { GlobalSettings, WireGuardClient, WireGuardServer } from '../../core/models/api.models';
import {
  ClientsService,
  ServerService,
  SettingsService,
  SmtpService,
} from '../../core/services/api.service';
import { DownloadService } from '../../core/services/download.service';
import { ClientFormModalComponent } from './client-form-modal/client-form-modal.component';
import { ClientConfigModalComponent } from './client-config-modal/client-config-modal.component';
import { ClientEmailModalComponent } from './client-email-modal/client-email-modal.component';
import { ClientQrModalComponent } from './client-qr-modal/client-qr-modal.component';

/** Modal display modes */
type ModalMode = 'create' | 'edit' | null;

// A multiple of 2, 3 and 4: the grid stays full whatever its column count.
const PAGE_SIZE = 24;

interface SetupChecklist {
  endpointAddress: boolean;
  serverInterface: boolean;
}

@Component({
  selector: 'app-clients',
  imports: [
    ErrorField,
    RouterLink,
    PagerComponent,
    ClientFormModalComponent,
    ClientConfigModalComponent,
    ClientQrModalComponent,
    ClientEmailModalComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './clients.component.html',
  styleUrls: ['./client-modal.css', './clients.component.css'],
})
export class ClientsComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly clientsService = inject(ClientsService);
  private readonly smtpService = inject(SmtpService);
  private readonly settingsService = inject(SettingsService);
  private readonly serverService = inject(ServerService);
  private readonly download = inject(DownloadService);

  // ── Data signals ──────────────────────────────────────────────────────────
  readonly clients = signal<WireGuardClient[]>([]);
  readonly page = signal(0);
  readonly pageSize = PAGE_SIZE;
  /** Counts over every client, not only the page shown. */
  readonly total = signal(0);
  readonly enabledCount = signal(0);
  readonly loading = signal(true);
  readonly setupLoading = signal(true);
  readonly error = signal<ApiError | null>(null);
  readonly setupChecklist = signal<SetupChecklist>({
    endpointAddress: false,
    serverInterface: false,
  });

  // ── Modal state signals ───────────────────────────────────────────────────
  readonly modalMode = signal<ModalMode>(null);
  readonly selectedClient = signal<WireGuardClient | null>(null);
  readonly deleteTarget = signal<WireGuardClient | null>(null);

  // ── Client whose configuration, QR code or email dialog is open ───────────
  readonly configClient = signal<WireGuardClient | null>(null);
  readonly qrClient = signal<WireGuardClient | null>(null);
  readonly emailTarget = signal<WireGuardClient | null>(null);
  readonly defaultEmailLanguage = signal<string>('en');

  // ── Computed values ───────────────────────────────────────────────────────
  readonly canCreateClients = computed(() => {
    const checklist = this.setupChecklist();
    return checklist.endpointAddress && checklist.serverInterface;
  });
  readonly missingSetupItems = computed(() => {
    const checklist = this.setupChecklist();
    const items: string[] = [];

    if (!checklist.endpointAddress) {
      items.push('Endpoint Address');
    }

    if (!checklist.serverInterface) {
      items.push('WireGuard interface configuration');
    }

    return items;
  });

  ngOnInit(): void {
    this.loadClients();
    this.loadDefaultEmailLanguage();
    this.loadSetupChecklist();
  }

  loadDefaultEmailLanguage(): void {
    this.smtpService
      .get()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: settings => {
          const language = settings.default_email_language ?? 'en';
          this.defaultEmailLanguage.set(language);
        },
        error: () => {
          this.defaultEmailLanguage.set('en');
        },
      });
  }

  loadSetupChecklist(): void {
    this.setupLoading.set(true);

    forkJoin({
      settings: this.settingsService
        .get()
        .pipe(catchError(err => of(err?.status === 404 ? null : null))),
      server: this.serverService
        .get()
        .pipe(catchError(err => of(err?.status === 404 ? null : null))),
    })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: ({ settings, server }) => {
          this.setupChecklist.set({
            endpointAddress: this.hasEndpointAddress(settings),
            serverInterface: this.hasServerInterface(server),
          });
          this.setupLoading.set(false);
        },
        error: () => {
          this.setupChecklist.set({
            endpointAddress: false,
            serverInterface: false,
          });
          this.setupLoading.set(false);
        },
      });
  }

  private hasEndpointAddress(settings: GlobalSettings | null): boolean {
    return Boolean(settings?.endpoint_address?.trim());
  }

  private hasServerInterface(server: WireGuardServer | null): boolean {
    return Boolean(server?.address?.trim() && server?.public_key?.trim() && server?.listen_port);
  }

  loadClients(): void {
    this.loading.set(true);
    this.error.set(null);

    this.clientsService
      .list(PAGE_SIZE, this.page() * PAGE_SIZE)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: result => {
          // The last client of the last page was deleted: show the page before.
          if (result.items.length === 0 && this.page() > 0) {
            this.goToPage(this.page() - 1);
            return;
          }
          this.clients.set(result.items);
          this.total.set(result.total);
          this.enabledCount.set(result.enabled);
          this.loading.set(false);
        },
        error: err => {
          this.error.set((err as ApiError) ?? 'Failed to load clients');
          this.loading.set(false);
        },
      });
  }

  goToPage(page: number): void {
    this.page.set(page);
    this.loadClients();
  }

  /** Open the creation dialog, once the server is set up. */
  openCreateModal(): void {
    if (!this.canCreateClients()) return;
    this.selectedClient.set(null);
    this.modalMode.set('create');
  }

  openEditModal(client: WireGuardClient): void {
    this.selectedClient.set(client);
    this.modalMode.set('edit');
  }

  closeModal(): void {
    this.modalMode.set(null);
    this.selectedClient.set(null);
  }

  clientSaved(): void {
    this.closeModal();
    this.loadClients();
  }

  toggleEnabled(client: WireGuardClient): void {
    this.clientsService
      .update(client.id, { enabled: !client.enabled })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({ next: () => this.loadClients() });
  }

  openDeleteConfirm(client: WireGuardClient): void {
    this.deleteTarget.set(client);
  }

  confirmDelete(): void {
    const target = this.deleteTarget();
    if (!target) return;

    this.clientsService
      .delete(target.id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          this.deleteTarget.set(null);
          this.loadClients();
        },
        error: err => this.error.set((err as ApiError) ?? 'Failed to delete client'),
      });
  }

  downloadConfig(client: WireGuardClient): void {
    this.clientsService
      .getConfig(client.id, false)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: data => this.download.saveBlob(data.config, `${client.name}.conf`),
        error: (err: ApiError) => this.error.set(err),
      });
  }
}
