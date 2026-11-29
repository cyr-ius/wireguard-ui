import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { ApiError } from '../models/api-error.model';

@Component({
  selector: 'div-error',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [],
  templateUrl: './error-field.component.html',
  styleUrl: './error-field.component.css',
})
export class ErrorField {
  readonly errorRef = input<ApiError | null>(null);
  readonly successRef = input<string | null>(null);
}
