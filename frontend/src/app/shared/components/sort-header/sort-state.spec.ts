import { loadSort, nextSort, saveSort, SortState } from './sort-state';

const COLUMNS = ['name', 'email'] as const;
const FALLBACK: SortState<(typeof COLUMNS)[number]> = { column: 'name', order: 'asc' };

describe('sort state', () => {
  beforeEach(() => localStorage.clear());

  it('remembers the sort of a list', () => {
    saveSort('people', { column: 'email', order: 'desc' });

    expect(loadSort('people', COLUMNS, FALLBACK)).toEqual({ column: 'email', order: 'desc' });
  });

  it.each([
    ['nothing saved', null],
    ['not JSON', '{oops'],
    ['an unknown column', JSON.stringify({ column: 'password', order: 'asc' })],
    ['an unknown order', JSON.stringify({ column: 'email', order: 'random' })],
  ])('falls back to the default sort with %s', (_, saved) => {
    if (saved !== null) localStorage.setItem('wgui.sort.people', saved);

    expect(loadSort('people', COLUMNS, FALLBACK)).toEqual(FALLBACK);
  });

  it('flips the direction of the same column and starts another ascending', () => {
    expect(nextSort({ column: 'name', order: 'asc' }, 'name')).toEqual({
      column: 'name',
      order: 'desc',
    });
    expect(nextSort({ column: 'name', order: 'desc' }, 'email')).toEqual({
      column: 'email',
      order: 'asc',
    });
  });
});
