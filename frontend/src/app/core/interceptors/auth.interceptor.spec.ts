import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { authInterceptor } from './auth.interceptor';

describe('authInterceptor', () => {
  let http: HttpClient;
  let backend: HttpTestingController;

  beforeEach(() => {
    document.cookie = 'csrf_token=csrf-value';
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    backend.verify();
    document.cookie = 'csrf_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT';
  });

  it('sends the CSRF token and the cookies with a state-changing API call', () => {
    http.post('/api/clients', {}).subscribe();

    const req = backend.expectOne('/api/clients');
    expect(req.request.headers.get('X-CSRF-Token')).toBe('csrf-value');
    expect(req.request.withCredentials).toBe(true);
    req.flush({});
  });

  it('does not send the CSRF token with a read', () => {
    http.get('/api/clients').subscribe();

    const req = backend.expectOne('/api/clients');
    expect(req.request.headers.has('X-CSRF-Token')).toBe(false);
    req.flush([]);
  });

  it('never sends the CSRF token or the cookies to another origin', () => {
    const url = 'https://api.github.com/repos/x/y/releases/latest';
    http.post(url, {}).subscribe();

    const req = backend.expectOne(url);
    expect(req.request.headers.has('X-CSRF-Token')).toBe(false);
    expect(req.request.withCredentials).toBe(false);
    req.flush({});
  });
});
