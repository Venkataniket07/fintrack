import { DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import {
  AbstractControl,
  FormControl,
  FormGroup,
  ReactiveFormsModule,
  ValidatorFn,
} from '@angular/forms';
import { refusalOr } from '../../api-error';
import { RuleCategory } from '../../models/rules';
import { RulesService } from '../../rules.service';
import { DialogFrame } from '../../shared/dialog-frame';
import { Snackbar } from '../../shared/snackbar';
import { UnsavedAsk, guardUnsaved } from '../../shared/unsaved';
import { problemOf } from './rule-form';

const KEY = /^[a-z][a-z0-9_]*$/;

export const KINDS: { value: RuleCategory['kind']; label: string }[] = [
  { value: 'expense', label: 'Spending' },
  { value: 'income', label: 'Income' },
  { value: 'investment', label: 'Investment' },
  { value: 'transfer', label: 'Transfer' },
];

// A name as a key: lower case, letters and digits joined by underscores, starting with a letter.
export function keyOf(label: string): string {
  const k = label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
  return /^[a-z]/.test(k) ? k : '';
}

// Add a category to the draft, so a rule can give it. The key is made from the name until it is typed over.
@Component({
  selector: 'app-category-dialog',
  imports: [ReactiveFormsModule, DialogFrame, UnsavedAsk],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    .form {
      display: grid;
      gap: 16px;
    }
    .check {
      display: flex;
      align-items: center;
      gap: 8px;
      color: var(--ft-text);
      font-size: var(--ft-fs-label);
      font-weight: 400;
    }
  `,
  template: `
    <app-dialog-frame title="New category">
      <form class="form" [formGroup]="form" (ngSubmit)="save()" novalidate>
        <div class="field">
          <label for="cat-label">Name</label>
          <input id="cat-label" type="text" autocomplete="off" formControlName="label" />
          @if (shown(form.controls.label) && problem(form.controls.label); as p) {
            <p class="error" role="alert">{{ p }}</p>
          }
        </div>
        <div class="field">
          <label for="cat-key"
            >Key (lower-case letters, digits and _; it cannot change later)</label
          >
          <input
            id="cat-key"
            type="text"
            autocomplete="off"
            formControlName="key"
            (input)="typedKey = true"
          />
          @if (shown(form.controls.key) && problem(form.controls.key); as p) {
            <p class="error" role="alert">{{ p }}</p>
          }
        </div>
        <div class="field">
          <label for="cat-kind">Counts as</label>
          <select id="cat-kind" formControlName="kind">
            @for (k of kinds; track k.value) {
              <option [value]="k.value">{{ k.label }}</option>
            }
          </select>
        </div>
        <label class="check"
          ><input type="checkbox" formControlName="exclude_from_spend" /> Keep it out of the
          spending totals</label
        >
        @if (error()) {
          <p class="error" role="alert">{{ error() }}</p>
        }
        <div class="actions">
          <app-unsaved-ask [guard]="guard" />
          <button type="button" (click)="cancel()">Cancel</button>
          <button type="submit" class="primary" [disabled]="busy()">
            {{ busy() ? 'Adding…' : 'Add to the draft' }}
          </button>
        </div>
      </form>
    </app-dialog-frame>
  `,
})
export class CategoryDialog {
  private readonly ref = inject<DialogRef<string>>(DialogRef);
  private readonly svc = inject(RulesService);
  private readonly bar = inject(Snackbar);

  protected readonly kinds = KINDS;
  protected readonly problem = problemOf;
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected typedKey = false;
  private readonly taken = computed(
    () =>
      new Set(
        (this.svc.draft()?.ruleset ?? this.svc.active()?.ruleset)?.categories.map((c) => c.key) ??
          [],
      ),
  );

  protected readonly form = new FormGroup({
    label: new FormControl('', { nonNullable: true, validators: this.labelCheck() }),
    key: new FormControl('', { nonNullable: true, validators: this.keyCheck() }),
    kind: new FormControl<RuleCategory['kind']>('expense', { nonNullable: true }),
    exclude_from_spend: new FormControl(false, { nonNullable: true }),
  });

  private readonly opened = JSON.stringify(this.form.getRawValue());
  protected readonly guard = guardUnsaved(
    () => JSON.stringify(this.form.getRawValue()) !== this.opened,
  );

  constructor() {
    this.form.controls.label.valueChanges.subscribe((label) => {
      if (!this.typedKey) this.form.controls.key.setValue(keyOf(label));
    });
  }

  private labelCheck(): ValidatorFn {
    return (c: AbstractControl) => {
      const v = (c.value as string).trim();
      if (!v) return { problem: 'Give the category a name.' };
      return v.length > 200 ? { problem: 'Keep the name to 200 characters.' } : null;
    };
  }

  private keyCheck(): ValidatorFn {
    return (c: AbstractControl) => {
      const v = c.value as string;
      if (!KEY.test(v))
        return { problem: 'Start with a letter; then lower-case letters, digits or _.' };
      return this.taken().has(v) ? { problem: `The draft already has a category '${v}'.` } : null;
    };
  }

  protected shown(c: { touched: boolean; dirty: boolean }): boolean {
    return c.touched || c.dirty;
  }

  protected cancel() {
    this.ref.close();
  }

  protected save() {
    this.form.markAllAsTouched();
    if (this.form.invalid || this.busy()) return;
    const v = this.form.getRawValue();
    this.busy.set(true);
    this.error.set('');
    this.svc
      .addCategory({
        key: v.key,
        label: v.label.trim(),
        kind: v.kind,
        exclude_from_spend: v.exclude_from_spend,
      })
      .subscribe({
        next: () => {
          this.bar.show('Category added to the draft.');
          this.ref.close(v.key);
        },
        error: (e: unknown) => {
          this.busy.set(false);
          this.error.set(refusalOr(e, 'That did not save. Try again.'));
        },
      });
  }
}
