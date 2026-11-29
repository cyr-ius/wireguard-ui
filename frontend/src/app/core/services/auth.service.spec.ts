import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { AuthService, TokenResponse } from './auth.service';

const RESPONSE: TokenResponse = {
  access_token: 'jwt',
  token_type: 'bearer',
  user: { username: 'alice', roles: [{ name: 'admin' }], must_change_password: true },
};

describe('AuthService', () => {
  let auth: AuthService;

  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    auth = TestBed.inject(AuthService);
  });

  it('keeps the identity but never the token in sessionStorage', () => {
    auth.loginWithTokenResponse(RESPONSE);

    expect(auth.isAdmin()).toBe(true);
    expect(auth.mustChangePassword()).toBe(true);
    expect(sessionStorage.getItem('wg_auth')).not.toContain('jwt');
  });

  it('clears the forced password change once the password is changed', () => {
    auth.loginWithTokenResponse(RESPONSE);

    auth.passwordChanged();

    expect(auth.mustChangePassword()).toBe(false);
    expect(JSON.parse(sessionStorage.getItem('wg_auth')!).mustChangePassword).toBe(false);
  });

  it('forgets the user on logout', () => {
    auth.loginWithTokenResponse(RESPONSE);

    auth.logout();
    TestBed.inject(HttpTestingController).expectOne('/api/auth/logout').flush(null);

    expect(auth.isAuthenticated()).toBe(false);
    expect(sessionStorage.getItem('wg_auth')).toBeNull();
  });
});
