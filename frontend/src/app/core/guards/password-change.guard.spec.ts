import { TestBed } from '@angular/core/testing';
import {
  ActivatedRouteSnapshot,
  provideRouter,
  Router,
  RouterStateSnapshot,
  UrlTree,
} from '@angular/router';
import { AuthService } from '../services/auth.service';
import { passwordChangeGuard } from './password-change.guard';

function navigate(url: string): boolean | UrlTree {
  return TestBed.runInInjectionContext(() =>
    passwordChangeGuard({} as ActivatedRouteSnapshot, { url } as RouterStateSnapshot)
  ) as boolean | UrlTree;
}

function logIn(mustChangePassword: boolean): void {
  TestBed.inject(AuthService).loginWithTokenResponse({
    access_token: 'jwt',
    token_type: 'bearer',
    user: { username: 'alice', roles: [], must_change_password: mustChangePassword },
  });
}

describe('passwordChangeGuard', () => {
  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
  });

  it('sends a user who must change their password to the profile page', () => {
    logIn(true);

    const result = navigate('/clients');

    expect(TestBed.inject(Router).serializeUrl(result as UrlTree)).toBe('/profile');
    expect(navigate('/profile')).toBe(true);
  });

  it('lets other users go anywhere', () => {
    logIn(false);

    expect(navigate('/clients')).toBe(true);
  });
});
