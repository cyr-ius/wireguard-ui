import { ChangeDetectionStrategy, Component, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { SortHeaderComponent } from './sort-header.component';
import { SortState } from './sort-state';

@Component({
  imports: [SortHeaderComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './testing/sort-header-host.html',
})
class HostComponent {
  readonly sort = signal<SortState>({ column: 'name', order: 'asc' });
}

describe('SortHeaderComponent', () => {
  let fixture: ComponentFixture<HostComponent>;

  function header(column: string): HTMLTableCellElement {
    return fixture.nativeElement.querySelector(`[data-testid="sort-${column}"]`);
  }

  beforeEach(() => {
    fixture = TestBed.createComponent(HostComponent);
    fixture.detectChanges();
  });

  it('tells assistive technologies which column sorts the table', () => {
    expect(header('name').getAttribute('aria-sort')).toBe('ascending');
    expect(header('email').getAttribute('aria-sort')).toBe('none');
  });

  it('flips the direction when the sorted column is clicked again', () => {
    header('name').querySelector('button')!.click();
    fixture.detectChanges();

    expect(fixture.componentInstance.sort()).toEqual({ column: 'name', order: 'desc' });
    expect(header('name').getAttribute('aria-sort')).toBe('descending');
  });

  it('sorts by another column, ascending, when it is clicked', () => {
    header('email').querySelector('button')!.click();
    fixture.detectChanges();

    expect(fixture.componentInstance.sort()).toEqual({ column: 'email', order: 'asc' });
    expect(header('name').getAttribute('aria-sort')).toBe('none');
  });
});
