/**
 * Authentication service using Angular signals.
 * Stores the current user state reactively.
 * All role checks are mirrored from backend enforcement.
 */

import { HttpClient } from '@angular/common/http';
import { computed, DestroyRef, inject, Injectable, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router } from '@angular/router';
import { tap } from 'rxjs/operators';
import { ThemeService } from './theme.service';

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: {
    username: string;
    roles: Array<{ name: string }>;
    auth_source?: string;
    must_change_password?: boolean;
    theme?: string;
  };
}

export interface CurrentUser {
  username: string;
  role: 'admin' | 'user';
  authSource: string;
  /** The password was set by someone else: the API only allows changing it. */
  mustChangePassword: boolean;
}

const STORAGE_KEY = 'wg_auth';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly destroyRef = inject(DestroyRef);
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  private readonly theme = inject(ThemeService);

  // Reactive state
  private readonly _currentUser = signal<CurrentUser | null>(this._loadFromStorage());

  // Public computed signals
  readonly currentUser = this._currentUser.asReadonly();
  readonly isAuthenticated = computed(() => this._currentUser() !== null);
  readonly isAdmin = computed(() => this._currentUser()?.role === 'admin');
  readonly username = computed(() => this._currentUser()?.username ?? '');
  readonly authSource = computed(() => this._currentUser()?.authSource ?? 'local');
  readonly isOidc = computed(() => this.authSource() === 'oidc');
  readonly mustChangePassword = computed(() => this._currentUser()?.mustChangePassword === true);

  constructor() {
    // After a reload the session is still open: keep saving theme changes. The
    // theme itself comes from the local cache, which holds the latest choice.
    if (this._currentUser()) this.theme.signIn();
  }

  /** Login: exchange credentials for JWT token. */
  login(username: string, password: string) {
    return this.http
      .post<TokenResponse>('/api/auth/login', { username, password })
      .pipe(tap(response => this.applyTokenResponse(response)));
  }

  loginWithTokenResponse(response: TokenResponse): void {
    this.applyTokenResponse(response);
  }

  /** Record that the user replaced the password chosen for them. */
  passwordChanged(): void {
    const user = this._currentUser();
    if (user) {
      this.storeUser({ ...user, mustChangePassword: false });
    }
  }

  /** Logout: clear the server session cookie, local state, and redirect. */
  logout(): void {
    // Best-effort: the JWT cookie is HttpOnly, only the backend can clear it.
    this.http
      .post('/api/auth/logout', {})
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({ error: () => {} });
    this._currentUser.set(null);
    this.theme.signOut();
    sessionStorage.removeItem(STORAGE_KEY);
    this.router.navigate(['/login']);
  }

  private _loadFromStorage(): CurrentUser | null {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      return raw ? (JSON.parse(raw) as CurrentUser) : null;
    } catch {
      return null;
    }
  }

  private applyTokenResponse(response: TokenResponse): void {
    // The JWT is delivered as an HttpOnly cookie by the backend; we keep only
    // non-sensitive identity in sessionStorage to render the UI after a reload.
    const isAdmin = response.user.roles?.some(r => r.name === 'admin') ?? false;
    const user: CurrentUser = {
      username: response.user.username,
      role: isAdmin ? 'admin' : 'user',
      authSource: response.user.auth_source ?? 'local',
      mustChangePassword: response.user.must_change_password === true,
    };
    this.storeUser(user);
    this.theme.signIn(response.user.theme);
  }

  private storeUser(user: CurrentUser): void {
    this._currentUser.set(user);
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(user));
  }
}
