import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  input,
  model,
  signal,
} from '@angular/core';
import { FormValueControl, ValidationError } from '@angular/forms/signals';

@Component({
  selector: 'form-tags-field',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [],
  templateUrl: './form-field-tags.component.html',
  styleUrl: './form-field-tags.component.css',
})
export class FormTagsField implements FormValueControl<string[]> {
  value = model<string[]>([]);
  errors = input<readonly ValidationError.WithOptionalFieldTree[]>([]);
  disabled = input<boolean>(false);
  touched = model<boolean>(false);
  required = model<boolean>(false);
  invalid = model<boolean>(false);
  readonly = model<boolean>(false);

  readonly selectOptions = input<string[]>([]);
  readonly label = input.required<string>();
  readonly suggestionEnable = input<boolean>(false);
  readonly stopPropagation = input<boolean>(true);

  class = input<string>();
  inputValue = signal<string>('');
  readonly containerClass = computed(() => {
    const validity = !this.touched() ? '' : this.invalid() ? ' is-invalid' : ' is-valid';
    return (this.class() ?? '') + validity;
  });

  constructor() {
    // Side effect on the bound value: a disabled field holds no tags.
    effect(() => {
      if (this.disabled()) {
        this.value.set([]);
        this.inputValue.set('');
      }
    });
  }

  onInputChange(event: Event) {
    event.stopPropagation();
    const target = event.target as HTMLInputElement;
    this.inputValue.set(target.value);
  }

  onEnter(event: Event) {
    event.preventDefault();
    if (this.stopPropagation()) {
      event.stopPropagation();
    }
    this.addTag();
  }

  onBlur() {
    this.touched.set(true);
    this.addTag();
  }

  addTag() {
    const newValue = this.inputValue().trim();
    if (newValue && !this.value().includes(newValue)) {
      this.value.update(v => [...v, newValue]);
      this.inputValue.set('');
    }
  }

  addTagFromSuggestion(option: string) {
    if (!this.value().includes(option)) {
      this.value.update(v => [...v, option]);
    }
  }

  removeTag(tag: string) {
    this.value.update(v => v.filter(t => t !== tag));
  }
}
