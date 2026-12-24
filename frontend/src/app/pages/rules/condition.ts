import { Condition, Leaf } from '../../models/rules';
import { formatInr } from '../../shared/inr';
import table from './dsl-fields.json';

// The condition language's fields and operators. A copy of the backend's `app.rules.dsl`, held to it by
// `test_rules_frontend_table`, so the form offers only what the API accepts.
export type FieldKind = 'text' | 'paise' | 'direction' | 'id' | 'channel' | 'date';
export const FIELDS = table.fields as Record<string, { kind: FieldKind; ops: string[] }>;
export const FIELD_NAMES = Object.keys(FIELDS);
export const DIRECTIONS = table.directions;
export const CHANNELS = table.channels;
export const LIMITS = table.limits;

export const FIELD_LABEL: Record<string, string> = {
  subject: 'Subject',
  narration: 'Narration',
  payee: 'Payee',
  amount: 'Amount',
  direction: 'Direction',
  account: 'Account',
  channel: 'Channel',
  date: 'Date',
};

const TEXT_OP: Record<string, string> = {
  contains_word: 'has the word',
  contains_phrase: 'has the phrase',
  contains_substr: 'contains text',
  equals: 'is exactly',
  starts_with: 'starts with',
  in: 'is one of',
};
const NUMBER_OP: Record<string, string> = {
  equals: 'is exactly',
  gt: 'is above',
  gte: 'is at least',
  lt: 'is below',
  lte: 'is at most',
  between: 'is between',
  in: 'is one of',
};
const ENUM_OP: Record<string, string> = { equals: 'is', in: 'is one of' };

export function opLabel(field: string, op: string): string {
  const kind = FIELDS[field]?.kind;
  const names =
    kind === 'text' ? TEXT_OP : kind === 'paise' || kind === 'date' ? NUMBER_OP : ENUM_OP;
  return names[op] ?? op;
}

export const DIRECTION_LABEL: Record<string, string> = {
  debit: 'Debit (money out)',
  credit: 'Credit (money in)',
};

// ---- rupees and paise: whole numbers only, never a float -------------------------------------------------------

// "100" or "100.5" to 10000 or 10050 paise; null when it is not an amount.
export function rupeesToPaise(text: string): number | null {
  const m = /^(\d{1,12})(?:\.(\d{1,2}))?$/.exec(text.trim());
  return m ? Number(m[1]) * 100 + Number((m[2] ?? '').padEnd(2, '0')) : null;
}

export function paiseToRupees(paise: number): string {
  const cents = paise % 100;
  return `${Math.floor(paise / 100)}${cents ? `.${String(cents).padStart(2, '0').replace(/0$/, '')}` : ''}`;
}

// The form the backend compares text in: lower case, letters and digits, single spaces.
export function words(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim()
    .replace(/ +/g, ' ');
}

// ---- the condition as the form holds it -----------------------------------------------------------------------

export type Mode = 'all' | 'any' | 'none';

export interface LeafValue {
  kind: 'leaf';
  field: string;
  op: string;
  values: string[]; // text tests with one or more words, and every "is one of"
  value: string; // the one value of any other single test
  low: string;
  high: string;
}

export interface GroupValue {
  kind: 'group';
  mode: Mode;
  children: NodeValue[];
}

export type NodeValue = LeafValue | GroupValue;

// Text tests take several words (any of them matches); the others take one value, or a pair for between.
export const takesWords = (field: string, op: string) =>
  FIELDS[field]?.kind === 'text' && op !== 'between';
export const takesList = (field: string, op: string) => takesWords(field, op) || op === 'in';

export function emptyLeaf(field = 'narration'): LeafValue {
  const op = FIELDS[field]?.ops[0] ?? 'equals';
  return { kind: 'leaf', field, op, values: [], value: defaultValue(field), low: '', high: '' };
}

function defaultValue(field: string): string {
  const kind = FIELDS[field]?.kind;
  return kind === 'direction' ? DIRECTIONS[0] : kind === 'channel' ? CHANNELS[0] : '';
}

export function emptyGroup(): GroupValue {
  return { kind: 'group', mode: 'all', children: [emptyLeaf()] };
}

// ---- API condition to form value -------------------------------------------------------------------------------

function text(field: string, v: string | number): string {
  return FIELDS[field]?.kind === 'paise' && typeof v === 'number' ? paiseToRupees(v) : String(v);
}

function leafValue(c: Leaf): LeafValue {
  const base = emptyLeaf(c.field);
  base.op = c.op;
  if (c.op === 'between')
    return { ...base, low: text(c.field, c.low), high: text(c.field, c.high) };
  if (c.op === 'in') return { ...base, values: c.values.map((v) => text(c.field, v)) };
  return takesWords(c.field, c.op)
    ? { ...base, values: [String(c.value)] }
    : { ...base, value: text(c.field, c.value) };
}

type WordTest = Leaf & { value: string | number };

// Two or more tests of one text field and operator, which differ only in the word.
function sameTests(items: Condition[]): WordTest[] | null {
  const first = items[0];
  if (items.length < 2 || !('field' in first) || first.op === 'in' || first.op === 'between')
    return null;
  if (!takesWords(first.field, first.op)) return null;
  const same = items.every(
    (i) => 'field' in i && 'value' in i && i.field === first.field && i.op === first.op,
  );
  return same ? (items as WordTest[]) : null;
}

// Several such tests, any of which will do, are one row of words.
// Only "any" reads as words: the row means "any of these", so an "all" of the same tests would be saved as "any".
function asWords(op: 'all' | 'any', items: Condition[]): LeafValue | null {
  const tests = op === 'any' ? sameTests(items) : null;
  return tests
    ? {
        ...emptyLeaf(tests[0].field),
        op: tests[0].op,
        values: tests.map((t) => String(t.value)),
      }
    : null;
}

function nodeValue(c: Condition): NodeValue {
  if (c.op === 'all' || c.op === 'any') {
    return (
      asWords(c.op, c.items) ?? { kind: 'group', mode: c.op, children: c.items.map(nodeValue) }
    );
  }
  if (c.op === 'not') {
    const inner = c.item;
    return {
      kind: 'group',
      mode: 'none',
      children: inner.op === 'any' ? inner.items.map(nodeValue) : [nodeValue(inner)],
    };
  }
  return leafValue(c);
}

// The rule's `when` as the group the form edits; a single test or a row of words sits in a group of its own.
export function toValue(when: Condition): GroupValue {
  const n = nodeValue(when);
  return n.kind === 'group' ? n : { kind: 'group', mode: 'all', children: [n] };
}

// ---- form value to API condition -------------------------------------------------------------------------------

function api(field: string, v: string): string | number {
  const kind = FIELDS[field].kind;
  return kind === 'paise'
    ? (rupeesToPaise(v) as number)
    : kind === 'id'
      ? Number(v)
      : kind === 'text'
        ? v.trim()
        : v;
}

function leafCondition(l: LeafValue): Condition {
  if (l.op === 'between')
    return { op: 'between', field: l.field, low: api(l.field, l.low), high: api(l.field, l.high) };
  if (l.op === 'in')
    return { op: 'in', field: l.field, values: l.values.map((v) => api(l.field, v)) };
  const one = (v: string): Condition =>
    ({ op: l.op, field: l.field, value: api(l.field, v) }) as Condition;
  if (!takesWords(l.field, l.op)) return one(l.value);
  return l.values.length === 1 ? one(l.values[0]) : { op: 'any', items: l.values.map(one) };
}

function combine(op: 'all' | 'any', items: Condition[]): Condition {
  return items.length === 1 ? items[0] : { op, items };
}

// The condition a valid form value stands for. A group of one is its only member; "none of" is `not`, over `any` when
// it has several.
export function toCondition(n: NodeValue): Condition {
  if (n.kind === 'leaf') return leafCondition(n);
  const items = n.children.map(toCondition);
  if (n.mode === 'none') return { op: 'not', item: combine('any', items) };
  return combine(n.mode, items);
}

// ---- the condition in words, for the tables -------------------------------------------------------------------

export interface Part {
  text: string;
  strong?: boolean;
  more?: Part[]; // the rest of a long list, which a card holds back until asked
}

export type AccountName = (id: number) => string;

function valueText(field: string, v: string | number, accountName: AccountName): string {
  const kind = FIELDS[field]?.kind;
  if (kind === 'paise' && typeof v === 'number') return formatInr(v, { whole: true });
  if (kind === 'id') return accountName(Number(v));
  return String(v);
}

function join(parts: Part[][], word: string): Part[] {
  return parts.flatMap((p, i) => (i ? [{ text: ` ${word} ` }, ...p] : p));
}

// How many values of a list are said before the rest are held back.
const LISTED = 4;

function list(values: Part[]): Part[] {
  const parts = values.flatMap((v, i) => (i ? [{ text: ', ' }, v] : [v]));
  const cut = LISTED * 2 - 1;
  return values.length > LISTED
    ? [...parts.slice(0, cut), { text: '', more: parts.slice(cut) }]
    : parts;
}

// One field tested for several words: whether one is enough, or all of them are needed.
function rowPhrase(op: string, quantity: 'any' | 'all'): string {
  if (op === 'contains_word') return `has ${quantity} of the words`;
  if (op === 'contains_phrase') return `has ${quantity} of the phrases`;
  if (op === 'contains_substr') return `contains ${quantity} of the texts`;
  if (op === 'starts_with') return `starts with ${quantity} of`;
  return `is exactly ${quantity === 'any' ? 'one' : 'all'} of`;
}

// A word and a phrase of one field differ only in length, so a sentence can list them together. The form cannot: it
// keeps one operator to a row.
function wordsOrPhrases(items: Condition[]): WordTest[] | null {
  const first = items[0];
  const fits = items.every(
    (i) =>
      (i.op === 'contains_word' || i.op === 'contains_phrase') &&
      'field' in first &&
      i.field === first.field,
  );
  return items.length > 1 && fits ? (items as WordTest[]) : null;
}

function leafParts(c: Leaf, accountName: AccountName): Part[] {
  const head: Part = { text: `${FIELD_LABEL[c.field] ?? c.field} ${opLabel(c.field, c.op)} ` };
  const strong = (v: string | number): Part => ({
    text: valueText(c.field, v, accountName),
    strong: true,
  });
  if (c.op === 'between') return [head, strong(c.low), { text: ' and ' }, strong(c.high)];
  if (c.op === 'in') return [head, ...list(c.values.map(strong))];
  return [head, strong(c.value)];
}

export function describe(
  c: Condition,
  accountName: AccountName = (id) => `account ${id}`,
  nested = false,
): Part[] {
  if (c.op === 'all' || c.op === 'any') {
    const same = sameTests(c.items);
    const tests = same ?? wordsOrPhrases(c.items);
    if (tests) {
      const { field, op } = tests[0];
      const phrase = same ? rowPhrase(op, c.op) : `has ${c.op} of the words or phrases`;
      return [
        { text: `${FIELD_LABEL[field]} ${phrase} ` },
        ...list(tests.map((t) => ({ text: String(t.value), strong: true }))),
      ];
    }
    const inner = join(
      c.items.map((i) => describe(i, accountName, true)),
      c.op === 'all' ? 'and' : 'or',
    );
    return nested ? [{ text: '(' }, ...inner, { text: ')' }] : inner;
  }
  if (c.op === 'not') return [{ text: 'not ' }, ...describe(c.item, accountName, true)];
  return leafParts(c, accountName);
}
