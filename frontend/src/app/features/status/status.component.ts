/**
 * Status page: displays live stats of every WireGuard interface and its peers.
 * Uses signals + toSignal() for reactive data flow; transfer rates come from
 * the counters of two consecutive readings.
 */

import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import {
  catchError,
  EMPTY,
  finalize,
  interval,
  merge,
  scan,
  startWith,
  Subject,
  switchMap,
} from 'rxjs';
import { InterfaceStatus } from '../../core/models/api.models';
import { ApiService, WgStatus } from '../../core/services/api.service';
import { SortHeaderComponent } from '../../shared/components/sort-header/sort-header.component';
import { loadSort, saveSort, SortState } from '../../shared/components/sort-header/sort-state';
import {
  formatAge,
  formatBytes,
  formatRate,
  handshakeAge,
  HandshakeFilter,
  interfaceRate,
  PEER_SORT_COLUMNS,
  PeerSortColumn,
  peerRates,
  rateKey,
  visiblePeers,
} from './peers';

interface Readings {
  previous?: WgStatus;
  current?: WgStatus;
}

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

  private readonly readings = toSignal(
    this.status$.pipe(
      scan<WgStatus, Readings>((last, current) => ({ previous: last.current, current }), {})
    ),
    { initialValue: {} as Readings }
  );

  readonly status = computed(() => this.readings().current);
  readonly rates = computed(() => peerRates(this.readings().previous, this.status()));
  readonly hasPeers = computed(() =>
    (this.status()?.interfaces ?? []).some(iface => iface.peers.length > 0)
  );

  readonly formatAge = formatAge;
  readonly formatBytes = formatBytes;
  readonly formatRate = formatRate;
  readonly handshakeAge = handshakeAge;
  readonly interfaceRate = interfaceRate;
  readonly rateKey = rateKey;

  /** Peers of `iface` that match the search and the filter, sorted. */
  peersOf(iface: InterfaceStatus) {
    return visiblePeers(iface.peers, this.search(), this.handshakeFilter(), this.sort());
  }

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
