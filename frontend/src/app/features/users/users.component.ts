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
  email,
  form,
  FormField,
  FormRoot,
  minLength,
  readonly,
  required,
} from '@angular/forms/signals';
import { firstValueFrom } from 'rxjs';
import { ErrorField } from '../../core/applets/error-field.component';
import { FormExtraFields } from '../../core/applets/form-extra-fields.component';
import { ApiError } from '../../core/models/api-error.model';
import { passwordPolicy } from '../../core/validators/password-policy';
import { Role, User, UserCreate, UserUpdate } from '../../core/models/api.models';
import { UsersService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { PagerComponent } from '../../shared/components/pager/pager.component';
import { PasswordPolicyComponent } from '../../shared/components/password-policy/password-policy.component';

type ModalMode = 'create' | 'edit' | null;

const PAGE_SIZE = 25;

@Component({
  selector: 'app-users',
  standalone: true,
  imports: [
    FormRoot,
    FormField,
    FormExtraFields,
    ErrorField,
    PasswordPolicyComponent,
    PagerComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './users.component.html',
  styleUrls: ['./users.component.css'],
})
export class UsersComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly usersService = inject(UsersService);
  private readonly authService = inject(AuthService);

  readonly users = signal<User[]>([]);
  readonly page = signal(0);
  readonly pageSize = PAGE_SIZE;
  readonly total = signal(0);
  readonly roles = signal<Role[]>([]);
  readonly loading = signal(true);
  readonly error = signal<ApiError | null>(null);
  readonly formError = signal<ApiError | null>(null);
  readonly modalMode = signal<ModalMode>(null);
  readonly selectedUser = signal<User | null>(null);
  readonly deleteTarget = signal<User | null>(null);

  readonly currentUsername = computed(() => this.authService.currentUser()?.username ?? '');
  readonly isEditingOidc = computed(
    () => this.modalMode() === 'edit' && this.selectedUser()?.auth_source === 'oidc'
  );

  private readonly userInit = {
    id: '',
    username: '',
    email: '',
    first_name: '',
    last_name: '',
    password: '',
    active: true,
    role_ids: [] as number[],
  };
  readonly userModel = signal({ ...this.userInit });
  readonly userForm = form(
    this.userModel,
    p => {
      required(p.username, { message: 'Username is required' });
      required(p.password, {
        message: 'Password is required',
        when: () => this.modalMode() === 'create',
      });
      required(p.email);
      required(p.role_ids, { message: 'At least one role is required' });
      email(p.email, { message: 'Invalid email format' });
      minLength(p.username, 3, { message: 'String should have at least 3 characters' });
      passwordPolicy(p.password);
      readonly(p.username, () => this.modalMode() === 'edit');
      // Identity fields of OIDC accounts are owned by the identity provider.
      readonly(p.email, () => this.isEditingOidc());
      readonly(p.first_name, () => this.isEditingOidc());
      readonly(p.last_name, () => this.isEditingOidc());
      readonly(p.password, () => this.isEditingOidc());
    },
    {
      submission: {
        action: async () => this.saveUser(),
      },
    }
  );

  ngOnInit(): void {
    this.loadData();
  }

  loadData(): void {
    this.loading.set(true);
    this.usersService
      .list(PAGE_SIZE, this.page() * PAGE_SIZE)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: result => {
          // The last user of the last page was deleted: show the page before.
          if (result.items.length === 0 && this.page() > 0) {
            this.goToPage(this.page() - 1);
            return;
          }
          this.users.set(result.items);
          this.total.set(result.total);
          this.loading.set(false);
        },
        error: err => {
          this.error.set((err as ApiError) ?? 'Failed to load users');
          this.loading.set(false);
        },
      });
    this.usersService
      .getRoles()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: roles => this.roles.set(roles),
      });
  }

  goToPage(page: number): void {
    this.page.set(page);
    this.loadData();
  }

  openCreateModal(): void {
    this.userForm().reset({ ...this.userInit });
    this.formError.set(null);
    this.modalMode.set('create');
  }

  openEditModal(user: User): void {
    this.selectedUser.set(user);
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
    this.formError.set(null);
    this.modalMode.set('edit');
  }

  closeModal(): void {
    this.modalMode.set(null);
    this.selectedUser.set(null);
    this.formError.set(null);
  }

  async saveUser(): Promise<void> {
    this.formError.set(null);
    const mode = this.modalMode();
    const { id: _id, ...formData } = this.userModel();
    try {
      if (mode === 'create') {
        await firstValueFrom(this.usersService.create(formData satisfies UserCreate));
        this.closeModal();
        this.loadData();
      } else {
        const id = this.selectedUser()!.id;
        const { username: _username, password, ...rest } = formData;
        // OIDC identities are managed by the provider: only local authorization
        // (roles, active status) may be updated.
        const payload: UserUpdate = this.isEditingOidc()
          ? { active: rest.active, role_ids: rest.role_ids }
          : password
            ? { ...rest, password }
            : rest;
        await firstValueFrom(this.usersService.update(id, payload));
        this.closeModal();
        this.loadData();
      }
    } catch (err: unknown) {
      this.formError.set((err as ApiError) ?? `Failed to ${mode} user`);
    }
  }

  confirmDelete(): void {
    const target = this.deleteTarget();
    if (!target) return;
    this.usersService
      .delete(target.id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          this.deleteTarget.set(null);
          this.loadData();
        },
        error: (err: unknown) => this.error.set((err as ApiError) ?? 'Failed to delete user'),
      });
  }

  isRoleSelected(roleId: number): boolean {
    return this.userForm.role_ids().value()?.includes(roleId) ?? false;
  }

  toggleRole(roleId: number): void {
    const current = this.userForm.role_ids().value() ?? [];
    const updated = current.includes(roleId)
      ? current.filter(id => id !== roleId)
      : [...current, roleId];
    this.userForm.role_ids().value.set(updated);
  }
}
