import { TestBed } from '@angular/core/testing';
import {
  ActivatedRouteSnapshot,
  provideRouter,
  Router,
  RouterStateSnapshot,
  UrlTree,
} from '@angular/router';
import { AuthService } from '../services/auth.service';
import { adminGuard } from './admin.guard';

function canOpen(): boolean | UrlTree {
  return TestBed.runInInjectionContext(() =>
    adminGuard({} as ActivatedRouteSnapshot, {} as RouterStateSnapshot)
  ) as boolean | UrlTree;
}

describe('adminGuard', () => {
  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
  });

  it.each([
    ['admin', true],
    ['user', false],
  ])('lets a user with the %s role in: %s', (role, allowed) => {
    TestBed.inject(AuthService).loginWithTokenResponse({
      access_token: 'jwt',
      token_type: 'bearer',
      user: { username: 'alice', roles: [{ name: role }] },
    });

    const result = canOpen();

    if (allowed) {
      expect(result).toBe(true);
    } else {
      expect(TestBed.inject(Router).serializeUrl(result as UrlTree)).toBe('/status');
    }
  });
});
