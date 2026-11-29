import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

/** Previous / next controls and the "page x / y" position of a paginated list. */
@Component({
  selector: 'app-pager',
  templateUrl: './pager.component.html',
  styleUrl: './pager.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PagerComponent {
  /** Index of the page shown, starting at 0. */
  readonly page = input.required<number>();
  readonly pageSize = input.required<number>();
  readonly total = input.required<number>();
  /** Text shown after the total, e.g. "event(s)". */
  readonly itemLabel = input('item(s)');
  /** Emits the index of the page to show. */
  readonly pageChange = output<number>();

  protected readonly pageCount = computed(() =>
    Math.max(1, Math.ceil(this.total() / this.pageSize()))
  );
  protected readonly hasPrevious = computed(() => this.page() > 0);
  protected readonly hasNext = computed(() => (this.page() + 1) * this.pageSize() < this.total());

  protected previous(): void {
    if (this.hasPrevious()) this.pageChange.emit(this.page() - 1);
  }

  protected next(): void {
    if (this.hasNext()) this.pageChange.emit(this.page() + 1);
  }
}
