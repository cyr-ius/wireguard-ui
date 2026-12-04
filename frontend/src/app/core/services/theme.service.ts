import { DOCUMENT } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { Injectable, Injector, computed, effect, inject, signal } from '@angular/core';

export type ThemeMode = 'auto' | 'light' | 'dark';
type ResolvedTheme = 'light' | 'dark';

const STORAGE_KEY = 'wg_theme_mode';

@Injectable({ providedIn: 'root' })
export class ThemeService {
  // HttpClient is read when needed: its auth interceptor needs AuthService,
  // which needs this service.
  private readonly injector = inject(Injector);
  private readonly document = inject(DOCUMENT);
  private readonly root = this.document.documentElement;
  /** A user is signed in: a change of theme is saved on their account. */
  private signedIn = false;
  private readonly mediaQuery =
    this.document.defaultView?.matchMedia?.('(prefers-color-scheme: dark)') ?? null;
  private readonly _systemTheme = signal<ResolvedTheme>(
    this.mediaQuery?.matches ? 'dark' : 'light'
  );
  private readonly _mode = signal<ThemeMode>(this.loadMode());

  readonly mode = this._mode.asReadonly();
  readonly resolvedTheme = computed<ResolvedTheme>(() => {
    const mode = this._mode();
    if (mode === 'auto') return this._systemTheme();
    return mode;
  });

  constructor() {
    this.mediaQuery?.addEventListener('change', event => {
      this._systemTheme.set(event.matches ? 'dark' : 'light');
    });

    effect(() => {
      const mode = this._mode();
      const resolved = this.resolvedTheme();

      this.root.setAttribute('data-theme', resolved);
      this.root.setAttribute('data-theme-mode', mode);
      this.root.setAttribute('data-bs-theme', resolved);

      localStorage.setItem(STORAGE_KEY, mode);
    });
  }

  /** Change the theme; once signed in, it is saved on the account for every device. */
  setMode(mode: ThemeMode): void {
    this._mode.set(mode);
    if (this.signedIn) {
      // Best effort: the theme still applies here if the request fails.
      this.injector
        .get(HttpClient)
        .put('/api/auth/me/theme', { theme: mode })
        .subscribe({ error: () => {} });
    }
  }

  /** A user signed in: show the theme of their account, when the API gave it. */
  signIn(accountMode?: string): void {
    this.signedIn = true;
    if (accountMode === 'auto' || accountMode === 'light' || accountMode === 'dark') {
      this._mode.set(accountMode);
    }
  }

  /** The user signed out: the theme stays as is, but is no longer saved. */
  signOut(): void {
    this.signedIn = false;
  }

  private loadMode(): ThemeMode {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw === 'dark' || raw === 'light' || raw === 'auto') {
      return raw;
    }
    return 'auto';
  }
}
