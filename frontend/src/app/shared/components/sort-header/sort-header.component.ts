import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { nextSort, SortState } from './sort-state';

/** Header cell that sorts its table: click to sort, click again to flip the direction. */
@Component({
  selector: 'th[appSortHeader]',
  templateUrl: './sort-header.component.html',
  styleUrl: './sort-header.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[attr.aria-sort]': 'ariaSort()' },
})
export class SortHeaderComponent {
  /** Column this header sorts by, as the API names it. */
  readonly appSortHeader = input.required<string>();
  readonly sort = input.required<SortState>();
  readonly sortChange = output<SortState>();

  protected readonly active = computed(() => this.sort().column === this.appSortHeader());
  protected readonly ariaSort = computed(() => {
    if (!this.active()) return 'none';
    return this.sort().order === 'asc' ? 'ascending' : 'descending';
  });

  protected toggle(): void {
    this.sortChange.emit(nextSort(this.sort(), this.appSortHeader()));
  }
}
