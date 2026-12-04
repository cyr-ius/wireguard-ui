/**
 * Status page: displays live WireGuard interface and peer stats.
 * Uses signals + toSignal() for reactive data flow.
 */

import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { catchError, EMPTY, finalize, interval, merge, startWith, Subject, switchMap } from 'rxjs';
import { ApiService, WgStatus } from '../../core/services/api.service';
import { SortHeaderComponent } from '../../shared/components/sort-header/sort-header.component';
import { loadSort, saveSort, SortState } from '../../shared/components/sort-header/sort-state';
import { HandshakeFilter, PEER_SORT_COLUMNS, PeerSortColumn, visiblePeers } from './peers';

const SORT_KEY = 'status-peers';
// Most recent handshake first.
const DEFAULT_SORT: SortState<PeerSortColumn> = { column: 'latest_handshake', order: 'asc' };

@Component({
  selector: 'app-status',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [SortHeaderComponent],
  templateUrl: './status.component.html',
  styleUrl: './status.component.css',
})
export class StatusComponent {
  private readonly api = inject(ApiService);
  private readonly refresh$ = new Subject<void>();

  readonly isRefreshing = signal(false);
  readonly search = signal('');
  readonly handshakeFilter = signal<HandshakeFilter>('');
  readonly sort = signal(loadSort(SORT_KEY, PEER_SORT_COLUMNS, DEFAULT_SORT));

  // Auto-refresh every 10 seconds, and at once on "Refresh". A failed request
  // keeps the last status shown and the polling alive.
  private readonly status$ = merge(interval(10_000).pipe(startWith(0)), this.refresh$).pipe(
    switchMap(() =>
      this.api.getStatus().pipe(
        catchError(() => EMPTY),
        finalize(() => this.isRefreshing.set(false))
      )
    )
  );

  readonly status = toSignal<WgStatus>(this.status$);

  readonly peerCount = computed(() => this.status()?.peers?.length ?? 0);
  readonly isRunning = computed(() => this.status()?.is_running ?? false);
  readonly peers = computed(() =>
    visiblePeers(this.status()?.peers ?? [], this.search(), this.handshakeFilter(), this.sort())
  );

  refresh(): void {
    this.isRefreshing.set(true);
    this.refresh$.next();
  }

  sortBy(sort: SortState): void {
    this.sort.set(sort as SortState<PeerSortColumn>);
    saveSort(SORT_KEY, sort);
  }

  filterHandshake(value: string): void {
    this.handshakeFilter.set(value as HandshakeFilter);
  }
}
