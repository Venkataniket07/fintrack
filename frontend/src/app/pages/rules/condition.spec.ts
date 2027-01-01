import { Condition } from '../../models/rules';
import {
  FIELDS,
  Part,
  describe as words_of,
  paiseToRupees,
  rupeesToPaise,
  toCondition,
  toValue,
  words,
} from './condition';

const flatten = (parts: Part[]): string =>
  parts.map((p) => p.text + (p.more ? flatten(p.more) : '')).join('');
const text = (c: Condition) => flatten(words_of(c, (id) => `Account ${id}`));

describe('rupees and paise', () => {
  it('turns an amount into whole paise without a float', () => {
    expect(rupeesToPaise('100')).toBe(10000);
    expect(rupeesToPaise('100.5')).toBe(10050);
    expect(rupeesToPaise('0.05')).toBe(5);
    expect(rupeesToPaise(' 18000.00 ')).toBe(1800000);
  });

  it('refuses what is not an amount', () => {
    for (const bad of ['', '1e3', '-5', '1,000', '1.234', '₹5', 'abc', '1.'])
      expect(rupeesToPaise(bad)).toBeNull();
  });

  it('writes paise as rupees and reads them back', () => {
    for (const p of [0, 5, 10, 10050, 1800000, 123456789])
      expect(rupeesToPaise(paiseToRupees(p))).toBe(p);
    expect(paiseToRupees(10050)).toBe('100.5');
    expect(paiseToRupees(1800000)).toBe('18000');
  });
});

describe('words', () => {
  it('is the form the backend compares text in', () => {
    expect(words('  Big-Basket  *UPI* ')).toBe('big basket upi');
  });
});

describe('the language table', () => {
  it('gives each field at least one operator, and between only to numbers and dates', () => {
    for (const [name, f] of Object.entries(FIELDS)) {
      expect(f.ops.length, name).toBeGreaterThan(0);
      expect(f.ops.includes('between'), name).toBe(f.kind === 'paise' || f.kind === 'date');
    }
  });
});

describe('a condition and its form value', () => {
  const swiggy: Condition = { op: 'contains_word', field: 'narration', value: 'swiggy' };
  const debit: Condition = { op: 'equals', field: 'direction', value: 'debit' };

  it('keeps one row of words for tests of one field that any of which will do', () => {
    const when: Condition = {
      op: 'all',
      items: [{ op: 'any', items: [swiggy, { ...swiggy, value: 'zomato' }] }, debit],
    };
    const v = toValue(when);
    expect(v.mode).toBe('all');
    expect(v.children.length).toBe(2);
    expect(v.children[0]).toMatchObject({
      kind: 'leaf',
      field: 'narration',
      op: 'contains_word',
      values: ['swiggy', 'zomato'],
    });
    expect(toCondition(v)).toEqual(when);
  });

  it('puts a lone test in a group of its own and writes it back as the test', () => {
    const v = toValue(swiggy);
    expect(v).toMatchObject({
      kind: 'group',
      mode: 'all',
      children: [{ kind: 'leaf', values: ['swiggy'] }],
    });
    expect(toCondition(v)).toEqual(swiggy);
  });

  it('shows an amount in rupees and writes it in paise', () => {
    const when: Condition = { op: 'between', field: 'amount', low: 10000, high: 500050 };
    const leaf = toValue(when).children[0];
    expect(leaf).toMatchObject({ low: '100', high: '5000.5' });
    expect(toCondition(toValue(when))).toEqual(when);
  });

  it('keeps an "is one of" list and a number of an account as the number it is', () => {
    const when: Condition = {
      op: 'all',
      items: [{ op: 'in', field: 'account', values: [2, 3] }, debit],
    };
    expect(toCondition(toValue(when))).toEqual(when);
  });

  it('reads "not" over "any" as none of these, and "not" over one test as none of one', () => {
    const none: Condition = {
      op: 'not',
      item: { op: 'any', items: [debit, { ...debit, field: 'channel', value: 'ATM' }] },
    };
    const v = toValue(none);
    expect(v).toMatchObject({ mode: 'none' });
    expect(v.children.length).toBe(2);
    expect(toCondition(v)).toEqual(none);
    const one: Condition = { op: 'not', item: debit };
    expect(toCondition(toValue(one))).toEqual(one);
  });

  it('keeps "not" over "all" by nesting it in a group, so the meaning is the same', () => {
    const not: Condition = { op: 'not', item: { op: 'all', items: [debit, swiggy] } };
    expect(toCondition(toValue(not))).toEqual(not);
  });

  it('keeps "all of" two tests of one field and operator as all, never as a row of words', () => {
    const both: Condition = { op: 'all', items: [swiggy, { ...swiggy, value: 'order' }] };
    const v = toValue(both);
    expect(v.mode).toBe('all');
    expect(v.children.length).toBe(2);
    expect(toCondition(v)).toEqual(both);
    const nested: Condition = { op: 'any', items: [debit, both] };
    expect(toCondition(toValue(nested))).toEqual(nested);
  });

  it('says "all of the words" for tests of one field that must all match', () => {
    expect(text({ op: 'all', items: [swiggy, { ...swiggy, value: 'order' }] })).toBe(
      'Narration has all of the words swiggy, order',
    );
  });

  it('is its own inverse for every shape the language has', () => {
    const shapes: Condition[] = [
      swiggy,
      { op: 'any', items: [swiggy, debit] },
      { op: 'all', items: [swiggy, { ...swiggy, value: 'order' }] },
      { op: 'in', field: 'channel', values: ['UPI', 'IMPS'] },
      { op: 'gte', field: 'date', value: '2026-04-01' },
      { op: 'starts_with', field: 'payee', value: 'asha' },
      { op: 'contains_substr', field: 'subject', value: 'zomato' },
      {
        op: 'all',
        items: [
          { op: 'any', items: [swiggy, debit] },
          { op: 'not', item: { op: 'lt', field: 'amount', value: 100 } },
        ],
      },
    ];
    for (const s of shapes) {
      const once = toCondition(toValue(s));
      expect(toCondition(toValue(once))).toEqual(once);
    }
  });
});

describe('a condition in words', () => {
  it('says each kind of test', () => {
    expect(text({ op: 'contains_word', field: 'narration', value: 'swiggy' })).toBe(
      'Narration has the word swiggy',
    );
    expect(text({ op: 'between', field: 'amount', low: 10000, high: 500000 })).toBe(
      'Amount is between ₹100.00 and ₹5,000.00',
    );
    expect(text({ op: 'equals', field: 'direction', value: 'credit' })).toBe('Direction is credit');
    expect(text({ op: 'in', field: 'account', values: [1, 2] })).toBe(
      'Account is one of Account 1, Account 2',
    );
  });

  it('lists the words of one row and brackets what is nested', () => {
    const w = (v: string): Condition => ({ op: 'contains_word', field: 'narration', value: v });
    expect(text({ op: 'any', items: [w('uber'), w('ola')] })).toBe(
      'Narration has any of the words uber, ola',
    );
    const phrase = (v: string): Condition => ({ op: 'contains_phrase', field: 'payee', value: v });
    expect(text({ op: 'any', items: [phrase('a b'), phrase('c d')] })).toBe(
      'Payee has any of the phrases a b, c d',
    );
    const d: Condition = { op: 'equals', field: 'direction', value: 'debit' };
    expect(text({ op: 'all', items: [{ op: 'any', items: [d, w('x')] }, d] })).toBe(
      '(Direction is debit or Narration has the word x) and Direction is debit',
    );
    expect(text({ op: 'not', item: d })).toBe('not Direction is debit');
  });

  it('reads words and phrases of one field as one list', () => {
    const items: Condition[] = [
      { op: 'contains_word', field: 'subject', value: 'cred' },
      { op: 'contains_phrase', field: 'subject', value: 'credit card' },
    ];
    expect(text({ op: 'any', items })).toBe(
      'Subject has any of the words or phrases cred, credit card',
    );
    expect(toValue({ op: 'any', items }).children.length).toBe(2);
    expect(
      text({
        op: 'any',
        items: [items[0], { op: 'contains_phrase', field: 'payee', value: 'credit card' }],
      }),
    ).toBe('Subject has the word cred or Payee has the phrase credit card');
  });

  it('holds a long row back after its fourth value', () => {
    const w = (v: string): Condition => ({ op: 'contains_word', field: 'narration', value: v });
    const parts = words_of({ op: 'any', items: ['a', 'b', 'c', 'd', 'e', 'f'].map(w) });
    const held = parts.find((p) => p.more)!;
    expect(held.more!.filter((p) => p.strong).map((p) => p.text)).toEqual(['e', 'f']);
    expect(flatten(parts)).toBe('Narration has any of the words a, b, c, d, e, f');
    const four = words_of({ op: 'any', items: ['a', 'b', 'c', 'd'].map(w) });
    expect(four.some((p) => p.more)).toBe(false);
  });
});
