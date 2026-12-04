import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ThemeService } from './theme.service';

describe('ThemeService', () => {
  let theme: ThemeService;
  let http: HttpTestingController;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    theme = TestBed.inject(ThemeService);
    http = TestBed.inject(HttpTestingController);
  });

  it('takes the theme of the account and saves the next choice on it', () => {
    theme.setMode('light');
    http.expectNone('/api/auth/me/theme');

    theme.signIn('dark');
    expect(theme.mode()).toBe('dark');

    theme.setMode('auto');
    const request = http.expectOne('/api/auth/me/theme');
    expect(request.request.method).toBe('PUT');
    expect(request.request.body).toEqual({ theme: 'auto' });
    request.flush(null);

    theme.signOut();
    theme.setMode('dark');
    http.verify();
  });
});
