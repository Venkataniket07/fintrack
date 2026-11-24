import {
  AbstractControl,
  FormArray,
  FormControl,
  FormGroup,
  ValidationErrors,
} from '@angular/forms';
import {
  FIELDS,
  GroupValue,
  LIMITS,
  LeafValue,
  Mode,
  NodeValue,
  emptyLeaf,
  rupeesToPaise,
  takesList,
  takesWords,
  words,
} from './condition';

// The tests of a rule as Angular reactive forms: a group holds tests and groups, a test holds a field, an operator and
// its value. Every control's value is a string (or a list of them), the way the page types it; `condition.ts` turns the
// form's value into the API's condition.
export type LeafForm = FormGroup<{
  field: FormControl<string>;
  op: FormControl<string>;
  values: FormControl<string[]>;
  value: FormControl<string>;
  low: FormControl<string>;
  high: FormControl<string>;
}>;

export interface GroupControls {
  mode: FormControl<Mode>;
  children: FormArray<NodeForm>;
}
export type GroupForm = FormGroup<GroupControls>;
export type NodeForm = LeafForm | GroupForm;

// A group inside a group inside a group is as deep as the page goes. The API allows eight levels, and a group of
// "none of" uses two, so this stays well inside it.
export const MAX_GROUP_DEPTH = 3;

export const isGroup = (n: NodeForm): n is GroupForm => 'children' in n.controls;

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;

function realDay(text: string): boolean {
  const d = new Date(`${text}T00:00:00Z`);
  return ISO_DAY.test(text) && !Number.isNaN(d.getTime()) && d.toISOString().startsWith(text);
}

// What is wrong with one test, in a sentence, or null.
export function leafProblem(v: Omit<LeafValue, 'kind'>): string | null {
  const kind = FIELDS[v.field]?.kind;
  if (!kind) return 'Choose what to look at.';
  if (v.op === 'between') {
    const [lo, hi] = [v.low.trim(), v.high.trim()];
    if (!lo || !hi) return 'Fill in both ends.';
    const bad = [lo, hi].find((x) => oneProblem(kind, x));
    if (bad !== undefined) return oneProblem(kind, bad);
    const [a, b] = kind === 'paise' ? [rupeesToPaise(lo), rupeesToPaise(hi)] : [lo, hi];
    return (a as number | string) > (b as number | string)
      ? 'The first end is above the second.'
      : null;
  }
  if (takesList(v.field, v.op)) {
    if (v.values.length === 0) return 'Add at least one value.';
    if (v.values.length > LIMITS.maxItems) return `At most ${LIMITS.maxItems} values.`;
    for (const x of v.values) {
      const p = oneProblem(kind, x, v.op);
      if (p) return p;
    }
    return null;
  }
  return oneProblem(kind, v.value.trim(), v.op);
}

function oneProblem(kind: string, x: string, op = ''): string | null {
  if (!x) return 'Fill this in.';
  if (kind === 'text') {
    if (x.length > LIMITS.maxText) return `Keep each to ${LIMITS.maxText} characters.`;
    const w = words(x);
    if (!w) return 'Use letters or digits.';
    if (op === 'contains_word' && w.includes(' '))
      return 'One word only; use "has the phrase" for more.';
    return null;
  }
  if (kind === 'paise')
    return rupeesToPaise(x) === null ? 'Write an amount such as 100 or 100.50.' : null;
  if (kind === 'date') return realDay(x) ? null : 'Write the day as YYYY-MM-DD.';
  if (kind === 'id') return /^[1-9]\d*$/.test(x) ? null : 'Choose an account.';
  return null;
}

function leafValidator(control: AbstractControl): ValidationErrors | null {
  const problem = leafProblem((control as LeafForm).getRawValue());
  return problem ? { test: problem } : null;
}

function groupValidator(control: AbstractControl): ValidationErrors | null {
  return (control as GroupForm).controls.children.length
    ? null
    : { test: 'Add at least one test.' };
}

export function leafForm(v: LeafValue = emptyLeaf()): LeafForm {
  const nn = { nonNullable: true } as const;
  return new FormGroup(
    {
      field: new FormControl(v.field, nn),
      op: new FormControl(v.op, nn),
      values: new FormControl(v.values, nn),
      value: new FormControl(v.value, nn),
      low: new FormControl(v.low, nn),
      high: new FormControl(v.high, nn),
    },
    { validators: leafValidator },
  );
}

export function groupForm(v: GroupValue): GroupForm {
  return new FormGroup<GroupControls>(
    {
      mode: new FormControl(v.mode, { nonNullable: true }),
      children: new FormArray<NodeForm>(v.children.map(nodeForm)),
    },
    { validators: groupValidator },
  );
}

export function nodeForm(v: NodeValue): NodeForm {
  return v.kind === 'group' ? groupForm(v) : leafForm(v);
}

export function valueOf(n: NodeForm): NodeValue {
  if (isGroup(n)) {
    const g = n.getRawValue() as { mode: Mode };
    return { kind: 'group', mode: g.mode, children: n.controls.children.controls.map(valueOf) };
  }
  return { kind: 'leaf', ...n.getRawValue() };
}

// Choosing another field starts the test over: the old operator and value may not apply to it.
export function changeField(leaf: LeafForm, field: string) {
  const fresh = emptyLeaf(field);
  leaf.setValue({ field, op: fresh.op, values: [], value: fresh.value, low: '', high: '' });
}

// Moving between a list of values and a single one keeps what fits: the first of the list becomes the value.
export function changeOp(leaf: LeafForm, op: string) {
  const { field, values, value } = leaf.getRawValue();
  const wasList = takesList(field, leaf.controls.op.value);
  const nowList = takesList(field, op);
  const next = { op, values, value };
  if (wasList && !nowList && !takesWords(field, op)) next.value = values[0] ?? value;
  if (!wasList && nowList && value.trim()) next.values = [value.trim()];
  leaf.patchValue(next);
}

export function addWord(leaf: LeafForm, text: string) {
  const word = text.trim();
  const { values } = leaf.getRawValue();
  if (word && !values.includes(word)) leaf.controls.values.setValue([...values, word]);
  leaf.controls.values.markAsDirty();
}

export function removeWord(leaf: LeafForm, index: number) {
  leaf.controls.values.setValue(leaf.controls.values.value.filter((_, i) => i !== index));
  leaf.controls.values.markAsDirty();
}

// How many groups are inside one another from `g` down, counting `g`.
export function depth(g: GroupForm): number {
  return 1 + Math.max(0, ...g.controls.children.controls.filter(isGroup).map(depth));
}
