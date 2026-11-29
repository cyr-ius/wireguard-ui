export type SortOrder = 'asc' | 'desc';

/** Column a list is sorted by, and in which direction. */
export interface SortState<C extends string = string> {
  column: C;
  order: SortOrder;
}

const STORAGE_PREFIX = 'wgui.sort.';

/** Return the sort saved under `key`, or `fallback` when none is saved or it is not valid. */
export function loadSort<C extends string>(
  key: string,
  columns: readonly C[],
  fallback: SortState<C>
): SortState<C> {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(STORAGE_PREFIX + key) ?? 'null');
    if (
      typeof saved === 'object' &&
      saved !== null &&
      columns.includes((saved as SortState).column as C) &&
      ['asc', 'desc'].includes((saved as SortState).order)
    ) {
      return saved as SortState<C>;
    }
  } catch {
    // Unreadable or blocked storage: fall back to the default sort.
  }
  return fallback;
}

/** Remember `sort` under `key` for the next visit. */
export function saveSort(key: string, sort: SortState): void {
  try {
    localStorage.setItem(STORAGE_PREFIX + key, JSON.stringify(sort));
  } catch {
    // Storage full or blocked: the sort is simply not remembered.
  }
}

/** Sort after a click on `column`: the same column flips its direction, another starts ascending. */
export function nextSort<C extends string>(current: SortState<C>, column: C): SortState<C> {
  if (current.column === column) {
    return { column, order: current.order === 'asc' ? 'desc' : 'asc' };
  }
  return { column, order: 'asc' };
}
