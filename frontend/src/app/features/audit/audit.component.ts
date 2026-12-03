import { DatePipe } from '@angular/common';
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
import { ErrorField } from '../../core/applets/error-field.component';
import { PagerComponent } from '../../shared/components/pager/pager.component';
import { ApiError } from '../../core/models/api-error.model';
import { AUDIT_SORT_COLUMNS, AuditLogEntry, AuditSortColumn } from '../../core/models/api.models';
import { AuditService } from '../../core/services/api.service';
import { SortHeaderComponent } from '../../shared/components/sort-header/sort-header.component';
import { loadSort, saveSort, SortState } from '../../shared/components/sort-header/sort-state';

const PAGE_SIZE = 25;
const SORT_KEY = 'audit';
const DEFAULT_SORT: SortState<AuditSortColumn> = { column: 'created_at', order: 'desc' };
// Wait for a pause in the typing before searching.
const SEARCH_DELAY_MS = 300;

type ResultFilter = '' | 'true' | 'false';

@Component({
  selector: 'app-audit',
  standalone: true,
  imports: [ErrorField, DatePipe, PagerComponent, SortHeaderComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './audit.component.html',
  styleUrls: ['./audit.component.css'],
})
export class AuditComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly auditService = inject(AuditService);

  readonly entries = signal<AuditLogEntry[]>([]);
  readonly total = signal(0);
  readonly page = signal(0);
  readonly loading = signal(true);
  readonly error = signal<ApiError | null>(null);

  readonly pageSize = PAGE_SIZE;
  readonly sort = signal(loadSort(SORT_KEY, AUDIT_SORT_COLUMNS, DEFAULT_SORT));
  readonly search = signal('');
  readonly resultFilter = signal<ResultFilter>('');
  readonly hasFilters = computed(() => Boolean(this.search() || this.resultFilter()));
  private searchTimer: ReturnType<typeof setTimeout> | undefined;
  // Only the answer to the latest request is shown, whatever order they come back in.
  private latestRequest = 0;

  ngOnInit(): void {
    this.destroyRef.onDestroy(() => clearTimeout(this.searchTimer));
    this.load();
  }

  load(): void {
    const request = ++this.latestRequest;
    const result = this.resultFilter();
    this.loading.set(true);
    this.error.set(null);
    this.auditService
      .list({
        limit: PAGE_SIZE,
        offset: this.page() * PAGE_SIZE,
        sort: this.sort().column,
        order: this.sort().order,
        search: this.search().trim(),
        success: result === '' ? undefined : result === 'true',
      })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: result => {
          if (request !== this.latestRequest) return;
          this.entries.set(result.items);
          this.total.set(result.total);
          this.loading.set(false);
        },
        error: err => {
          if (request !== this.latestRequest) return;
          this.error.set(
            (err as ApiError) ?? { code: 'UNKNOWN', message: 'Failed to load audit log' }
          );
          this.loading.set(false);
        },
      });
  }

  goToPage(page: number): void {
    this.page.set(page);
    this.load();
  }

  sortBy(sort: SortState): void {
    this.sort.set(sort as SortState<AuditSortColumn>);
    saveSort(SORT_KEY, sort);
    this.goToPage(0);
  }

  onSearch(text: string): void {
    this.search.set(text);
    clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => this.goToPage(0), SEARCH_DELAY_MS);
  }

  filterResult(value: string): void {
    this.resultFilter.set(value as ResultFilter);
    this.goToPage(0);
  }

  clearFilters(): void {
    clearTimeout(this.searchTimer);
    this.search.set('');
    this.resultFilter.set('');
    this.goToPage(0);
  }

  actionLabel(action: string): string {
    return action.replace(/[._]/g, ' ');
  }
}
