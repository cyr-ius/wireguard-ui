import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  inject,
  input,
  OnInit,
  output,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { email, form, FormField, FormRoot, required } from '@angular/forms/signals';
import { firstValueFrom } from 'rxjs';
import { ErrorField } from '../../../core/applets/error-field.component';
import { FormExtraFields } from '../../../core/applets/form-extra-fields.component';
import { FormTagsField } from '../../../core/applets/form-field-tags.component';
import { ApiError } from '../../../core/models/api-error.model';
import { ClientCreate, ClientUpdate, WireGuardClient } from '../../../core/models/api.models';
import { ClientsService } from '../../../core/services/api.service';
import { EMAIL_LANGUAGES } from '../email-languages';

const EMPTY_CLIENT = {
  name: '',
  email: '',
  allocated_ips: '',
  allowed_ips: ['0.0.0.0/0', '::0'],
  use_server_dns: true,
  enabled: true,
  preshared_key: '',
  generate_preshared_key: true,
  remove_preshared_key: false,
  send_email: false,
  email_language: 'en',
};

/** Creates a client (no `client` given) or edits `client`. */
@Component({
  selector: 'app-client-form-modal',
  imports: [FormRoot, FormField, FormExtraFields, ErrorField, FormTagsField],
  templateUrl: './client-form-modal.component.html',
  styleUrls: ['../client-modal.css', './client-form-modal.component.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ClientFormModalComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly clientsService = inject(ClientsService);

  /** Client to edit; null to create one. */
  readonly client = input<WireGuardClient | null>(null);
  /** Language of the configuration email offered after a creation. */
  readonly defaultLanguage = input('en');
  readonly saved = output<void>();
  readonly closed = output<void>();

  protected readonly languages = EMAIL_LANGUAGES;
  protected readonly isCreate = computed(() => this.client() === null);
  protected readonly formError = signal<ApiError | null>(null);
  protected readonly suggestedIp = signal<string | null>(null);

  protected readonly clientModel = signal({ ...EMPTY_CLIENT });
  /** The generation is always off when editing a client. */
  protected readonly presharedKeyPlaceholder = computed(() => {
    if (this.client()?.preshared_key_set && !this.clientModel().remove_preshared_key) {
      return 'Saved — leave blank to keep it';
    }
    return this.clientModel().generate_preshared_key
      ? 'Leave empty to auto-generate'
      : 'Leave empty to skip';
  });
  /** What saving a new client does with the key; null when editing. */
  protected readonly presharedKeyHint = computed(() => {
    if (!this.isCreate()) return null;
    const { preshared_key, generate_preshared_key } = this.clientModel();
    if (preshared_key) return 'Your key will be used.';
    return generate_preshared_key
      ? 'A key is generated when you save. Enter one only to use your own.'
      : 'No preshared key will be used.';
  });
  protected readonly clientForm = form(
    this.clientModel,
    f => {
      required(f.name, { message: 'The name is required' });
      required(f.email, { message: 'The email is required' });
      required(f.allocated_ips, { message: 'Allocated ips are required' });
      required(f.allowed_ips, { message: 'Allowed ips are required' });
      required(f.email_language);
      email(f.email, { message: 'Invalid email address' });
    },
    { submission: { action: async () => this.save() } }
  );

  ngOnInit(): void {
    const client = this.client();
    if (client === null) {
      this.clientModel.set({ ...EMPTY_CLIENT, email_language: this.defaultLanguage() });
      this.suggestIp();
      return;
    }
    this.clientModel.set({
      name: client.name,
      email: client.email,
      allocated_ips: client.allocated_ips,
      allowed_ips: client.allowed_ips,
      use_server_dns: client.use_server_dns,
      enabled: client.enabled,
      // Never returned by the API: blank keeps the saved key.
      preshared_key: '',
      generate_preshared_key: false,
      remove_preshared_key: false,
      send_email: false,
      email_language: this.defaultLanguage(),
    });
  }

  /** Fill in the next free address of the server network. */
  protected suggestIp(): void {
    this.clientsService
      .suggestIp()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: response => {
          if (response.suggested_ip) {
            this.suggestedIp.set(response.suggested_ip);
            this.clientForm.allocated_ips().value.set(response.suggested_ip);
          }
        },
        error: () => this.suggestedIp.set(null),
      });
  }

  private async save(): Promise<void> {
    this.formError.set(null);
    const { remove_preshared_key: removeKey, ...data } = this.clientModel();
    const client = this.client();
    try {
      if (client === null) {
        await firstValueFrom(this.clientsService.create(data satisfies ClientCreate));
      } else {
        // These fields only apply to a creation.
        const {
          send_email: _sendEmail,
          email_language: _language,
          generate_preshared_key: _generate,
          preshared_key: key,
          ...fields
        } = data;
        const update: ClientUpdate = fields;
        if (key || removeKey) {
          update.preshared_key = key;
        }
        await firstValueFrom(this.clientsService.update(client.id, update));
      }
      this.saved.emit();
    } catch (err: unknown) {
      this.formError.set((err as ApiError) ?? 'Failed to save the client');
    }
  }
}
