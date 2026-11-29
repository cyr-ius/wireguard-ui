import { ComponentFixture, TestBed } from '@angular/core/testing';
import { PagerComponent } from './pager.component';

describe('PagerComponent', () => {
  let fixture: ComponentFixture<PagerComponent>;
  let emitted: number[];

  function render(page: number, total: number, pageSize = 10): void {
    fixture.componentRef.setInput('page', page);
    fixture.componentRef.setInput('pageSize', pageSize);
    fixture.componentRef.setInput('total', total);
    fixture.detectChanges();
  }

  function button(id: string): HTMLButtonElement {
    return fixture.nativeElement.querySelector(`[data-testid="${id}"]`);
  }

  function text(id: string): string {
    return fixture.nativeElement.querySelector(`[data-testid="${id}"]`).textContent.trim();
  }

  beforeEach(() => {
    fixture = TestBed.createComponent(PagerComponent);
    emitted = [];
    fixture.componentInstance.pageChange.subscribe(page => emitted.push(page));
  });

  it('shows the position and disables previous on the first page', () => {
    render(0, 25);

    expect(text('pager-position')).toBe('Page 1 / 3');
    expect(text('pager-total')).toBe('25 item(s)');
    expect(button('pager-previous').disabled).toBe(true);
    expect(button('pager-next').disabled).toBe(false);
  });

  it('disables next on the last page', () => {
    render(2, 25);

    expect(button('pager-next').disabled).toBe(true);
    expect(button('pager-previous').disabled).toBe(false);
  });

  it('shows one page when the list is empty', () => {
    render(0, 0);

    expect(text('pager-position')).toBe('Page 1 / 1');
    expect(button('pager-next').disabled).toBe(true);
  });

  it('emits the index of the page to show', () => {
    render(1, 25);

    button('pager-next').click();
    button('pager-previous').click();

    expect(emitted).toEqual([2, 0]);
  });

  it('labels the icon-only buttons', () => {
    render(0, 25);

    expect(button('pager-previous').getAttribute('aria-label')).toBe('Previous page');
    expect(button('pager-next').getAttribute('aria-label')).toBe('Next page');
  });
});
