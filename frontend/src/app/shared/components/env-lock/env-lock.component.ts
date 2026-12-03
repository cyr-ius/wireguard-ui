import { ChangeDetectionStrategy, Component, input } from '@angular/core';

/** Tells that a setting is set by an environment variable and cannot be changed here. */
@Component({
  selector: 'app-env-lock',
  templateUrl: './env-lock.component.html',
  styleUrl: './env-lock.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EnvLockComponent {
  /** Name of the environment variable that sets the field, if any. */
  readonly variable = input<string | undefined>();
}
