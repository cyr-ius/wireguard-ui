/**
 * Route guard: while the password must be changed, only the profile page opens.
 * Frontend counterpart to the backend, which refuses every other call (403).
 */

import { inject } from "@angular/core";
import { CanActivateChildFn, Router } from "@angular/router";
import { AuthService } from "../services/auth.service";

export const passwordChangeGuard: CanActivateChildFn = (_route, state) => {
  const auth = inject(AuthService);
  if (!auth.mustChangePassword() || state.url.startsWith("/profile")) {
    return true;
  }
  return inject(Router).createUrlTree(["/profile"]);
};
