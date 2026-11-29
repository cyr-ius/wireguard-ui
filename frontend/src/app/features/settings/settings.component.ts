import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  OnInit,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { form, FormField, FormRoot, max, min, required } from '@angular/forms/signals';
import { firstValueFrom } from 'rxjs';
import { ErrorField } from '../../core/applets/error-field.component';
import { FormExtraFields } from '../../core/applets/form-extra-fields.component';
import { FormTagsField } from '../../core/applets/form-field-tags.component';
import { ApiError } from '../../core/models/api-error.model';
import { SettingsService } from '../../core/services/api.service';

interface SettingsFormModel {
  endpoint_address: string;
  dns_servers: string[];
  mtu: number | null;
  persistent_keepalive: number | null;
  maintenance_mode: boolean;
}

@Component({
  selector: 'app-settings',
  standalone: true,
  imports: [FormRoot, FormField, FormExtraFields, ErrorField, FormTagsField],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './settings.component.html',
  styleUrls: ['./settings.component.css'],
})
export class SettingsComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly settingsService = inject(SettingsService);

  readonly loading = signal(true);
  readonly resetting = signal(false);
  readonly error = signal<ApiError | null>(null);
  readonly successMessage = signal<string | null>(null);

  private readonly settingsInit: SettingsFormModel = {
    endpoint_address: '',
    dns_servers: ['1.1.1.1', '8.8.8.8'],
    mtu: null,
    persistent_keepalive: null,
    maintenance_mode: false,
  };
  readonly settingsModel = signal({ ...this.settingsInit });
  readonly settingsForm = form(
    this.settingsModel,
    s => {
      required(s.endpoint_address, { message: 'Your endpoind address is required' });
      min(s.mtu, 576, { message: 'MTU must be at least 576' });
      min(s.persistent_keepalive, 0, {
        message: 'Keepalive must be a positive number',
      });
      max(s.mtu, 9000, { message: 'MTU must be at most 9000' });
      max(s.persistent_keepalive, 65535, {
        message: 'Keepalive must be at most 65535',
      });
      required(s.dns_servers, {
        message: 'At least one DNS server is required',
      });
    },
    {
      submission: {
        action: async () => this.save(),
      },
    }
  );

  ngOnInit(): void {
    this.loadSettings();
  }

  loadSettings(): void {
    this.settingsService
      .get()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: settings => {
          this.settingsModel.set({
            endpoint_address: settings.endpoint_address ?? '',
            dns_servers: settings.dns_servers ?? [],
            mtu: settings.mtu,
            persistent_keepalive: settings.persistent_keepalive,
            maintenance_mode: settings.maintenance_mode,
          });
          this.loading.set(false);
        },
        error: (err: ApiError) => {
          // No settings saved yet: start from the defaults.
          if (err.code !== 'NOT_FOUND') {
            this.error.set((err as ApiError) ?? 'Failed to load settings');
          } else {
            this.settingsForm().reset({ ...this.settingsInit });
          }
          this.loading.set(false);
        },
      });
  }

  async save(): Promise<void> {
    this.error.set(null);
    try {
      await firstValueFrom(this.settingsService.update(this.settingsModel()));
      this.successMessage.set('Settings saved successfully');
      setTimeout(() => this.successMessage.set(null), 4000);
    } catch (err: unknown) {
      this.error.set((err as ApiError) ?? 'Failed to save settings');
    }
  }

  resetSettings(): void {
    if (this.resetting()) return;

    this.resetting.set(true);
    this.error.set(null);
    this.successMessage.set(null);

    this.settingsService
      .reset()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: settings => {
          this.resetting.set(false);
          this.settingsForm().reset({ ...this.settingsInit });
          this.successMessage.set('Global settings reset successfully');
          setTimeout(() => this.successMessage.set(null), 4000);
        },
        error: err => {
          this.resetting.set(false);
          this.error.set((err as ApiError) ?? 'Failed to reset settings');
        },
      });
  }
}
