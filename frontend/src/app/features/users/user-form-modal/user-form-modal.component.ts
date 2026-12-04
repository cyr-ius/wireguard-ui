import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  input,
  OnInit,
  output,
  signal,
} from '@angular/core';
import {
  email,
  form,
  FormField,
  FormRoot,
  minLength,
  readonly,
  required,
} from '@angular/forms/signals';
import { firstValueFrom } from 'rxjs';
import { ErrorField } from '../../../core/applets/error-field.component';
import { FormExtraFields } from '../../../core/applets/form-extra-fields.component';
import { ApiError } from '../../../core/models/api-error.model';
import { Role, User, UserCreate, UserUpdate } from '../../../core/models/api.models';
import { UsersService } from '../../../core/services/api.service';
import { passwordPolicy } from '../../../core/validators/password-policy';
import { PasswordPolicyComponent } from '../../../shared/components/password-policy/password-policy.component';

const EMPTY_USER = {
  id: '',
  username: '',
  email: '',
  first_name: '',
  last_name: '',
  password: '',
  active: true,
  role_ids: [] as number[],
};

/** Creates a local user (no `user` given) or edits `user`. */
@Component({
  selector: 'app-user-form-modal',
  imports: [FormRoot, FormField, FormExtraFields, ErrorField, PasswordPolicyComponent],
  templateUrl: './user-form-modal.component.html',
  styleUrls: ['../user-modal.css', './user-form-modal.component.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class UserFormModalComponent implements OnInit {
  private readonly usersService = inject(UsersService);

  /** User to edit; null to create one. */
  readonly user = input<User | null>(null);
  readonly roles = input.required<Role[]>();
  readonly saved = output<void>();
  readonly closed = output<void>();

  protected readonly isCreate = computed(() => this.user() === null);
  /** The identity of an OIDC account belongs to its provider. */
  protected readonly isEditingOidc = computed(() => this.user()?.auth_source === 'oidc');
  protected readonly formError = signal<ApiError | null>(null);

  protected readonly userModel = signal({ ...EMPTY_USER });
  protected readonly userForm = form(
    this.userModel,
    p => {
      required(p.username, { message: 'Username is required' });
      required(p.password, { message: 'Password is required', when: () => this.isCreate() });
      required(p.email);
      required(p.role_ids, { message: 'At least one role is required' });
      email(p.email, { message: 'Invalid email format' });
      minLength(p.username, 3, { message: 'String should have at least 3 characters' });
      passwordPolicy(p.password);
      readonly(p.username, () => !this.isCreate());
      readonly(p.email, () => this.isEditingOidc());
      readonly(p.first_name, () => this.isEditingOidc());
      readonly(p.last_name, () => this.isEditingOidc());
      readonly(p.password, () => this.isEditingOidc());
    },
    { submission: { action: async () => this.save() } }
  );

  ngOnInit(): void {
    const user = this.user();
    if (user === null) return;
    this.userModel.set({
      id: String(user.id),
      username: user.username,
      email: user.email,
      first_name: user.first_name ?? '',
      last_name: user.last_name ?? '',
      password: '',
      active: user.active,
      role_ids: user.roles.map(r => r.id),
    });
  }

  protected isRoleSelected(roleId: number): boolean {
    return this.userForm.role_ids().value()?.includes(roleId) ?? false;
  }

  protected toggleRole(roleId: number): void {
    const current = this.userForm.role_ids().value() ?? [];
    const updated = current.includes(roleId)
      ? current.filter(id => id !== roleId)
      : [...current, roleId];
    this.userForm.role_ids().value.set(updated);
  }

  private async save(): Promise<void> {
    this.formError.set(null);
    const { id: _id, ...data } = this.userModel();
    const user = this.user();
    try {
      if (user === null) {
        await firstValueFrom(this.usersService.create(data satisfies UserCreate));
      } else {
        const { username: _username, password, ...rest } = data;
        // OIDC identities are managed by the provider: only local authorization
        // (roles, active status) may be updated.
        const payload: UserUpdate = this.isEditingOidc()
          ? { active: rest.active, role_ids: rest.role_ids }
          : password
            ? { ...rest, password }
            : rest;
        await firstValueFrom(this.usersService.update(user.id, payload));
      }
      this.saved.emit();
    } catch (err: unknown) {
      this.formError.set((err as ApiError) ?? 'Failed to save the user');
    }
  }
}
