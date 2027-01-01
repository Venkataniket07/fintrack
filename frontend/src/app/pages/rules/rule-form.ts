import {
  AbstractControl,
  FormControl,
  FormGroup,
  ValidationErrors,
  ValidatorFn,
} from '@angular/forms';
import { Rule, Ruleset } from '../../models/rules';
import { GroupForm, groupForm, valueOf } from './condition-form';
import { emptyGroup, toCondition, toValue } from './condition';
import { nextPriority, priorityTaken, refTaken } from '../../shared/ruleset-edit';

export const REF = /^[a-z0-9][a-z0-9_.-]{0,63}$/;
export const MAX_PRIORITY = 1_000_000;

export type RuleForm = FormGroup<{
  ref: FormControl<string>;
  priority: FormControl<number | null>;
  category: FormControl<string>;
  refund_eligible: FormControl<boolean>;
  when: GroupForm;
}>;

// The form of one rule. `rs` gives the draft's rules and categories as they are now (a category can be added while the
// form is open). `rule` is the rule being edited (or copied from the rules in use); null starts a new one at the next free order. `editing` is its name in the draft, so it is not counted as taking its own name and order.
export function ruleForm(rs: () => Ruleset, rule: Rule | null, editing: string | null): RuleForm {
  const nn = { nonNullable: true } as const;
  const refCheck: ValidatorFn = (c) => {
    const v = (c.value as string).trim();
    if (!v) return { problem: 'Give the rule a name.' };
    if (!REF.test(v))
      return { problem: 'Use lower-case letters, digits, dot, dash or underscore, up to 64.' };
    return refTaken(rs(), v, editing) ? { problem: `Another rule is called ${v}.` } : null;
  };
  const priorityCheck: ValidatorFn = (c) => {
    const v = c.value as number | null;
    if (v === null || !Number.isInteger(v) || v < 1 || v > MAX_PRIORITY)
      return { problem: `Use a whole number from 1 to ${MAX_PRIORITY}.` };
    return priorityTaken(rs(), v, editing)
      ? { problem: `${v} is the order of another rule.` }
      : null;
  };
  const categoryCheck: ValidatorFn = (c) => {
    const v = c.value as string;
    if (!v) return { problem: 'Choose a category.' };
    return rs().categories.some((x) => x.key === v)
      ? null
      : { problem: `The draft has no category '${v}'.` };
  };
  const form = new FormGroup({
    ref: new FormControl(rule?.ref ?? '', { ...nn, validators: refCheck }),
    priority: new FormControl<number | null>(rule?.priority ?? nextPriority(rs()), {
      validators: priorityCheck,
    }),
    category: new FormControl(rule?.category ?? '', { ...nn, validators: categoryCheck }),
    refund_eligible: new FormControl(rule?.refund_eligible ?? false, nn),
    when: groupForm(rule ? toValue(rule.when) : emptyGroup()),
  });
  // The refund choice depends on the category chosen.
  form.addValidators(refundCheck(rs));
  return form;
}

function refundCheck(rs: () => Ruleset) {
  return (c: AbstractControl): ValidationErrors | null => {
    const v = (c as RuleForm).getRawValue();
    const kind = rs().categories.find((x) => x.key === v.category)?.kind;
    return v.refund_eligible && kind && kind !== 'expense'
      ? { refund: 'Only a rule for an expense category can take refunds.' }
      : null;
  };
}

// The first sentence a control is wrong with, or null.
export const problemOf = (c: AbstractControl): string | null =>
  (c.errors?.['problem'] as string | undefined) ??
  (c.errors?.['test'] as string | undefined) ??
  null;

// The rule the form stands for; call it only when the form is valid.
export function ruleOf(form: RuleForm): Rule {
  const v = form.getRawValue();
  return {
    ref: v.ref.trim(),
    priority: v.priority as number,
    when: toCondition(valueOf(form.controls.when)),
    category: v.category,
    refund_eligible: v.refund_eligible,
  };
}

export type Place = 'ref' | 'priority' | 'category' | 'when' | 'refund_eligible' | 'form';

// Where an `invalid_ruleset` message belongs: it names the place as `rules.2.category: ...`. Anything else, such as a
// problem with the categories, is the whole form's.
export function placeOf(message: string): Place {
  const m = /^rules\.\d+\.(ref|priority|category|when|refund_eligible)\b/.exec(message);
  return (m?.[1] as Place | undefined) ?? 'form';
}
