import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  OnInit,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ErrorField } from '../../../core/applets/error-field.component';
import { ApiError } from '../../../core/models/api-error.model';
import { OidcService } from '../../../core/services/api.service';
import { AuthService } from '../../../core/services/auth.service';

@Component({
  selector: 'app-oidc-callback',
  changeDetection: ChangeDetectionStrategy.OnPush,
  standalone: true,
  imports: [RouterLink, ErrorField],
  templateUrl: './oidc-callback.component.html',
  styleUrl: './oidc-callback.component.css',
})
export class OidcCallbackComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly oidc = inject(OidcService);
  private readonly auth = inject(AuthService);

  readonly error = signal<ApiError | null>(null);

  ngOnInit(): void {
    const code = this.route.snapshot.queryParamMap.get('code');
    const state = this.route.snapshot.queryParamMap.get('state');

    if (!code) {
      this.error.set({ code: 'oidc', message: 'Missing authorization code.' } as ApiError);
      return;
    }
    // The backend checks the state against its HttpOnly flow cookie.
    if (!state) {
      this.error.set({ code: 'oidc', message: 'Invalid OIDC state.' } as ApiError);
      return;
    }

    this.oidc
      .callback(code, state)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: response => {
          this.auth.loginWithTokenResponse(response);
          this.router.navigate(['/']);
        },
        error: err => {
          this.error.set((err as ApiError) ?? 'OIDC authentication failed.');
        },
      });
  }
}
