import { Dialog, DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ReactiveFormsModule } from '@angular/forms';
import { refusalOr } from '../../api-error';
import { AccountsService } from '../../accounts.service';
import { Rule, Ruleset } from '../../models/rules';
import { RulesService, ruleCode } from '../../rules.service';
import { Callout } from '../../shared/callout';
import { DialogFrame, FRAME_CONFIG } from '../../shared/dialog-frame';
import { Dropdown } from '../../shared/dropdown';
import { Snackbar } from '../../shared/snackbar';
import { UnsavedAsk, guardUnsaved } from '../../shared/unsaved';
import { CategoryDialog } from './category-dialog';
import { ConditionGroup } from './condition-group';
import { Place, RuleForm, placeOf, problemOf, ruleForm, ruleOf } from './rule-form';

export interface RuleDialogData {
  // The rule to open: one from the draft, or from the rules in use to change. Null is a new rule.
  rule: Rule | null;
  // Its name in the draft, which the saved rule takes the place of; null when the draft has none of that name.
  editing: string | null;
}

const NOTHING: Ruleset = { categories: [], rules: [], refund_category: null };

// "rules.2.category: unknown category 'x'" as the sentence after the place.
const sentence = (message: string) => message.replace(/^[\w.]+?:\s*/, '');

// Add a rule to the draft, or change one. The rules in use are not edited: the saved rule goes into the draft, which is made
// from the rules in use when none is open.
@Component({
  selector: 'app-rule-dialog',
  imports: [ReactiveFormsModule, Callout, DialogFrame, ConditionGroup, Dropdown, UnsavedAsk],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './rule-dialog.scss',
  templateUrl: './rule-dialog.html',
})
export class RuleDialog implements OnInit {
  protected readonly data = inject<RuleDialogData>(DIALOG_DATA);
  private readonly ref = inject<DialogRef<boolean>>(DialogRef);
  private readonly dialog = inject(Dialog);
  protected readonly svc = inject(RulesService);
  protected readonly accounts = inject(AccountsService);
  private readonly bar = inject(Snackbar);

  // What the form checks against: the draft, or the rules in use while there is none.
  private readonly base = computed(
    () => this.svc.draft()?.ruleset ?? this.svc.active()?.ruleset ?? NOTHING,
  );
  protected readonly categories = computed(() => this.base().categories);
  protected readonly accountChoices = computed(() =>
    this.accounts.accounts().map((a) => ({ id: a.id, name: a.name })),
  );
  protected readonly form: RuleForm = ruleForm(
    () => this.base(),
    this.data.rule,
    this.data.editing,
  );
  protected readonly problem = problemOf;
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly opened = JSON.stringify(this.form.getRawValue());
  // A word still in its box is typed input too: it reaches the form only on Enter or on leaving the box.
  protected readonly guard = guardUnsaved(
    () =>
      JSON.stringify(this.form.getRawValue()) !== this.opened ||
      [...this.host.nativeElement.querySelectorAll<HTMLInputElement>('input.add')].some(
        (box) => box.value.trim() !== '',
      ),
  );

  private readonly order = toSignal(this.form.controls.priority.valueChanges, {
    initialValue: this.form.controls.priority.value,
  });
  // Where the typed order puts the rule among the others, in words; empty when it is not a free whole number.
  protected readonly around = computed(() => {
    const order = Number(this.order());
    const others = this.base()
      .rules.filter((r) => r.ref !== this.data.editing)
      .sort((a, b) => a.priority - b.priority);
    if (!Number.isInteger(order) || order < 1 || others.some((r) => r.priority === order))
      return '';
    const before = others.filter((r) => r.priority < order).at(-1);
    const after = others.find((r) => r.priority > order);
    const name = (r: Rule) => `${r.priority} ${r.ref}`;
    if (before && after) return `Tried after ${name(before)} and before ${name(after)}.`;
    if (before) return `Tried last, after ${name(before)}.`;
    return after ? `Tried first, before ${name(after)}.` : '';
  });

  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly stale = signal(false);
  protected readonly inDraft = computed(
    () =>
      this.data.editing !== null &&
      !!this.svc.draft()?.ruleset.rules.some((r) => r.ref === this.data.editing),
  );

  // A rule from the rules in use is a change to be made in the draft; one already in the draft is edited.
  protected readonly title = computed(() =>
    !this.data.rule ? 'Add a rule' : this.inDraft() ? 'Edit rule' : 'Change rule',
  );

  ngOnInit() {
    if (this.accounts.accounts().length === 0) this.accounts.load();
  }

  protected shown(c: { touched: boolean; dirty: boolean }): boolean {
    return c.touched || c.dirty;
  }

  protected refundNote(): string | null {
    return (this.form.errors?.['refund'] as string | undefined) ?? null;
  }

  protected newCategory(opener: HTMLElement) {
    const ref = this.dialog.open<string>(CategoryDialog, {
      ...FRAME_CONFIG,
      closeOnNavigation: false,
      restoreFocus: opener,
    });
    ref.closed.subscribe((key) => {
      if (key) this.form.controls.category.setValue(key);
    });
  }

  protected cancel() {
    this.ref.close(false);
  }

  protected save() {
    this.form.markAllAsTouched();
    this.error.set('');
    this.stale.set(false);
    if (this.form.invalid || this.busy()) return;
    this.busy.set(true);
    this.svc.saveRule(ruleOf(this.form), this.data.editing).subscribe({
      next: () => {
        this.bar.show('Saved to the draft.');
        this.ref.close(true);
      },
      error: (e: unknown) => {
        this.busy.set(false);
        this.refused(e);
      },
    });
  }

  protected remove() {
    if (!this.data.editing || this.busy()) return;
    this.busy.set(true);
    this.svc.removeRule(this.data.editing).subscribe({
      next: () => {
        this.bar.show('Removed from the draft.');
        this.ref.close(true);
      },
      error: (e: unknown) => {
        this.busy.set(false);
        this.refused(e);
      },
    });
  }

  // The draft was saved from somewhere else: read it again, and the form checks against what is there now.
  protected reload() {
    this.stale.set(false);
    this.svc.load(true);
  }

  // A refusal belongs beside the field the API names; anything else is said above the buttons.
  private refused(e: unknown) {
    const code = ruleCode(e);
    const message = refusalOr(e, 'That did not save. Try again.');
    if (code === 'stale_ruleset') {
      this.stale.set(true);
      return;
    }
    if (code === 'invalid_ruleset') {
      const place: Place = placeOf(message);
      const control =
        place === 'ref' || place === 'priority' || place === 'category'
          ? this.form.controls[place]
          : null;
      if (control) {
        control.setErrors({ problem: sentence(message) });
        control.markAsTouched();
        return;
      }
      this.error.set(sentence(message));
      return;
    }
    this.error.set(message);
  }
}
