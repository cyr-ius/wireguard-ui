import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { ThemeService } from '../../core/services/theme.service';
import { ProfileComponent } from './profile.component';

describe('ProfileComponent theme', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
  });

  afterEach(() => localStorage.clear());

  it('shows the current theme and applies the chosen one', () => {
    const theme = TestBed.inject(ThemeService);
    theme.setMode('dark');
    const fixture = TestBed.createComponent(ProfileComponent);
    fixture.detectChanges();
    const select: HTMLSelectElement = fixture.nativeElement.querySelector(
      '[data-testid="profile-theme"]'
    );
    expect(select.value).toBe('dark');

    select.value = 'light';
    select.dispatchEvent(new Event('change'));

    expect(theme.mode()).toBe('light');
  });

  it('ignores an unknown theme', () => {
    const theme = TestBed.inject(ThemeService);
    theme.setMode('dark');

    TestBed.createComponent(ProfileComponent).componentInstance.changeTheme('blue');

    expect(theme.mode()).toBe('dark');
  });
});
