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
import {
  Role,
  User,
  USER_SORT_COLUMNS,
  UserCreate,
  UserSortColumn,
  UserUpdate,
} from '../../core/models/api.models';
import { UsersService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { PagerComponent } from '../../shared/components/pager/pager.component';
import { PasswordPolicyComponent } from '../../shared/components/password-policy/password-policy.component';
import { SortHeaderComponent } from '../../shared/components/sort-header/sort-header.component';
import { loadSort, saveSort, SortState } from '../../shared/components/sort-header/sort-state';

type ModalMode = 'create' | 'edit' | null;

const PAGE_SIZE = 25;
const SORT_KEY = 'users';
const DEFAULT_SORT: SortState<UserSortColumn> = { column: 'username', order: 'asc' };
// Wait for a pause in the typing before searching.
const SEARCH_DELAY_MS = 300;

type ActiveFilter = '' | 'true' | 'false';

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
    SortHeaderComponent,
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
  readonly sort = signal(loadSort(SORT_KEY, USER_SORT_COLUMNS, DEFAULT_SORT));
  readonly search = signal('');
  readonly activeFilter = signal<ActiveFilter>('');
  readonly roleFilter = signal('');
  readonly hasFilters = computed(() =>
    Boolean(this.search() || this.activeFilter() || this.roleFilter())
  );
  private searchTimer: ReturnType<typeof setTimeout> | undefined;
  // Only the answer to the latest request is shown, whatever order they come back in.
  private latestRequest = 0;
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
    this.destroyRef.onDestroy(() => clearTimeout(this.searchTimer));
    this.loadData();
  }

  loadData(): void {
    this.loadUsers();
    this.usersService
      .getRoles()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: roles => this.roles.set(roles),
      });
  }

  loadUsers(): void {
    const request = ++this.latestRequest;
    const active = this.activeFilter();
    this.loading.set(true);
    this.usersService
      .list({
        limit: PAGE_SIZE,
        offset: this.page() * PAGE_SIZE,
        sort: this.sort().column,
        order: this.sort().order,
        search: this.search().trim(),
        active: active === '' ? undefined : active === 'true',
        role: this.roleFilter(),
      })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: result => {
          if (request !== this.latestRequest) return;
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
          if (request !== this.latestRequest) return;
          this.error.set((err as ApiError) ?? 'Failed to load users');
          this.loading.set(false);
        },
      });
  }

  goToPage(page: number): void {
    this.page.set(page);
    this.loadUsers();
  }

  sortBy(sort: SortState): void {
    this.sort.set(sort as SortState<UserSortColumn>);
    saveSort(SORT_KEY, sort);
    this.goToPage(0);
  }

  onSearch(text: string): void {
    this.search.set(text);
    clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => this.goToPage(0), SEARCH_DELAY_MS);
  }

  filterActive(value: string): void {
    this.activeFilter.set(value as ActiveFilter);
    this.goToPage(0);
  }

  filterRole(value: string): void {
    this.roleFilter.set(value);
    this.goToPage(0);
  }

  clearFilters(): void {
    clearTimeout(this.searchTimer);
    this.search.set('');
    this.activeFilter.set('');
    this.roleFilter.set('');
    this.goToPage(0);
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
