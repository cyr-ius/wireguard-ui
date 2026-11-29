import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { ApiError } from '../models/api-error.model';
import { AuthService } from '../services/auth.service';
import { SessionExpiredService } from '../services/session-expired.service';
import { errorInterceptor } from './error.interceptor';

const UNAUTHORIZED: ApiError = { code: 'UNAUTHORIZED', message: 'Could not validate credentials' };

describe('errorInterceptor', () => {
  let http: HttpClient;
  let backend: HttpTestingController;
  let auth: AuthService;
  let sessionExpired: SessionExpiredService;

  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(withInterceptors([errorInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
    auth = TestBed.inject(AuthService);
    sessionExpired = TestBed.inject(SessionExpiredService);
  });

  function failWith401(): unknown {
    let received: unknown;
    http.get('/api/clients').subscribe({ error: (err: unknown) => (received = err) });
    backend
      .expectOne('/api/clients')
      .flush(UNAUTHORIZED, { status: 401, statusText: 'Unauthorized' });
    // The logout call made by the interceptor.
    backend.match('/api/auth/logout').forEach(req => req.flush(null));
    return received;
  }

  it('shows the session-expired dialog and logs out when the session expires', () => {
    auth.loginWithTokenResponse({
      access_token: 'jwt',
      token_type: 'bearer',
      user: { username: 'alice', roles: [] },
    });

    const error = failWith401();

    expect(sessionExpired.isVisible()).toBe(true);
    expect(auth.isAuthenticated()).toBe(false);
    expect(error).toEqual(UNAUTHORIZED);
  });

  it('does not show the dialog for an anonymous request', () => {
    failWith401();

    expect(sessionExpired.isVisible()).toBe(false);
  });
});
