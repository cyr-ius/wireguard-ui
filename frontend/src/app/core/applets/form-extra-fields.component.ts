import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { createMetadataKey, FieldTree } from '@angular/forms/signals';

export const FIELD_INFO = createMetadataKey<string>();

@Component({
  selector: 'form-extra-fields',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [],
  templateUrl: './form-extra-fields.component.html',
  styleUrl: './form-extra-fields.component.css',
})
export class FormExtraFields<T> {
  readonly fieldRef = input.required<FieldTree<T>>();

  helpMessage = computed(() => {
    const field = this.fieldRef()();
    return field.metadata(FIELD_INFO)?.()!;
  });
}
