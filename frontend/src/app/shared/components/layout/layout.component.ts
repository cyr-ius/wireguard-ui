/**
 * Main layout shell with sidebar navigation.
 * Sidebar items are conditionally shown based on user role (mirrors backend guards).
 */

import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { AuthService } from '../../../core/services/auth.service';

// Below this viewport width the sidebar auto-collapses to the icon rail;
// the user can still expand it manually, and it re-collapses next time the
// breakpoint is crossed. Mirrors the CSS breakpoint in layout.component.css.
const COLLAPSE_BREAKPOINT = '(max-width: 900px)';

@Component({
  selector: 'app-layout',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  templateUrl: './layout.component.html',
  styleUrl: './layout.component.css',
})
export class LayoutComponent {
  readonly auth = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);

  private readonly narrowViewport =
    typeof window !== 'undefined' ? window.matchMedia(COLLAPSE_BREAKPOINT) : null;
  readonly sidebarCollapsed = signal(this.narrowViewport?.matches ?? false);

  constructor() {
    if (!this.narrowViewport) return;
    const onChange = (event: MediaQueryListEvent) => this.sidebarCollapsed.set(event.matches);
    this.narrowViewport.addEventListener('change', onChange);
    this.destroyRef.onDestroy(() => this.narrowViewport?.removeEventListener('change', onChange));
  }

  toggleSidebar(): void {
    this.sidebarCollapsed.update(v => !v);
  }

  logout(): void {
    this.auth.logout();
  }
}
