/**
 * Root application component.
 * Minimal shell - routing handles everything.
 */

import { ChangeDetectionStrategy, Component, inject } from "@angular/core";
import { RouterOutlet } from "@angular/router";
import { HealthService } from "./core/services/health.service";
import { ThemeService } from "./core/services/theme.service";
import { HealthlyComponent } from "./shared/components/healthly/healthly.component";
import { SessionExpiredModalComponent } from "./shared/components/session-expired-modal/session-expired-modal.component";

@Component({
  selector: "app-root",
  changeDetection: ChangeDetectionStrategy.OnPush,
  standalone: true,
  imports: [RouterOutlet, HealthlyComponent, SessionExpiredModalComponent],
  templateUrl: "./app.component.html",
  styleUrl: "./app.component.css",
})
export class AppComponent {
  // Initializes theme handling globally at app startup.
  private readonly _theme = inject(ThemeService);
  readonly health = inject(HealthService);
}
