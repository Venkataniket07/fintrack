import { rule, ruleset, category } from '../../testing/rules-fixture';
import { Condition } from '../../models/rules';
import { emptyLeaf } from './condition';
import {
  MAX_GROUP_DEPTH,
  addWord,
  changeField,
  changeOp,
  depth,
  groupForm,
  leafForm,
  leafProblem,
  removeWord,
  valueOf,
} from './condition-form';
import { placeOf, problemOf, ruleForm, ruleOf } from './rule-form';

const leaf = (over: Partial<ReturnType<typeof emptyLeaf>>) => ({ ...emptyLeaf(), ...over });

describe('what is wrong with a test', () => {
  it('wants a word for a text test, one word for "has the word", and some letters or digits', () => {
    expect(leafProblem(leaf({ values: [] }))).toBe('Add at least one value.');
    expect(leafProblem(leaf({ values: ['swiggy'] }))).toBeNull();
    expect(leafProblem(leaf({ values: ['big basket'] }))).toMatch(/One word only/);
    expect(leafProblem(leaf({ op: 'contains_phrase', values: ['big basket'] }))).toBeNull();
    expect(leafProblem(leaf({ values: ['***'] }))).toMatch(/letters or digits/);
    expect(leafProblem(leaf({ values: ['x'.repeat(201)] }))).toMatch(/Keep each/);
  });

  it('wants an amount in rupees, a real day, an account and ends in order', () => {
    const amount = { field: 'amount', op: 'gte' };
    expect(leafProblem(leaf({ ...amount, value: '' }))).toBe('Fill this in.');
    expect(leafProblem(leaf({ ...amount, value: '1e3' }))).toMatch(/amount/);
    expect(leafProblem(leaf({ ...amount, value: '100.50' }))).toBeNull();
    expect(leafProblem(leaf({ field: 'date', op: 'gte', value: '2026-02-30' }))).toMatch(
      /YYYY-MM-DD/,
    );
    expect(leafProblem(leaf({ field: 'date', op: 'gte', value: '2026-02-28' }))).toBeNull();
    expect(leafProblem(leaf({ field: 'account', op: 'equals', value: '' }))).toBe('Fill this in.');
    expect(leafProblem(leaf({ field: 'amount', op: 'between', low: '500', high: '100' }))).toMatch(
      /above/,
    );
    expect(
      leafProblem(leaf({ field: 'amount', op: 'between', low: '100', high: '500' })),
    ).toBeNull();
    expect(leafProblem(leaf({ field: 'amount', op: 'between', low: '100', high: '' }))).toMatch(
      /both ends/,
    );
    expect(leafProblem(leaf({ field: 'amount', op: 'between', low: '9', high: '10' }))).toBeNull(); // 9 < 10 as numbers
  });

  it('takes a direction or channel as chosen', () => {
    expect(leafProblem(leaf({ field: 'direction', op: 'equals', value: 'debit' }))).toBeNull();
    expect(leafProblem(leaf({ field: 'channel', op: 'in', values: [] }))).toBe(
      'Add at least one value.',
    );
  });
});

describe('the form of a test', () => {
  it('starts over when the field changes and keeps the words when a text operator changes', () => {
    const f = leafForm(leaf({ values: ['uber'] }));
    changeOp(f, 'starts_with');
    expect(f.getRawValue()).toMatchObject({ op: 'starts_with', values: ['uber'] });
    changeField(f, 'direction');
    expect(f.getRawValue()).toMatchObject({
      field: 'direction',
      op: 'equals',
      values: [],
      value: 'debit',
    });
  });

  it('turns a list into one value, and one value into a list, when "is one of" is chosen or left', () => {
    const f = leafForm(leaf({ field: 'amount', op: 'equals', value: '100' }));
    changeOp(f, 'in');
    expect(f.getRawValue().values).toEqual(['100']);
    f.controls.values.setValue(['100', '200']);
    changeOp(f, 'gte');
    expect(f.getRawValue().value).toBe('100');
  });

  it('adds a word once, trimmed, and removes one by place', () => {
    const f = leafForm(leaf({ values: [] }));
    addWord(f, ' uber ');
    addWord(f, 'uber');
    addWord(f, '   ');
    addWord(f, 'ola');
    expect(f.getRawValue().values).toEqual(['uber', 'ola']);
    removeWord(f, 0);
    expect(f.getRawValue().values).toEqual(['ola']);
  });

  it('is invalid until its test is complete', () => {
    const f = leafForm(leaf({ values: [] }));
    expect(f.valid).toBe(false);
    expect(problemOf(f)).toBe('Add at least one value.');
    addWord(f, 'uber');
    expect(f.valid).toBe(true);
  });
});

describe('the form of a group', () => {
  it('holds its tests and groups and gives back the value it was made from', () => {
    const v = {
      kind: 'group' as const,
      mode: 'any' as const,
      children: [
        leaf({ values: ['a'] }),
        { kind: 'group' as const, mode: 'none' as const, children: [leaf({ values: ['b'] })] },
      ],
    };
    expect(valueOf(groupForm(v))).toEqual(v);
  });

  it('is invalid with nothing in it, and says how deep its groups go', () => {
    const g = groupForm({ kind: 'group', mode: 'all', children: [] });
    expect(g.valid).toBe(false);
    expect(problemOf(g)).toBe('Add at least one test.');
    const nested = groupForm({
      kind: 'group',
      mode: 'all',
      children: [
        {
          kind: 'group',
          mode: 'any',
          children: [{ kind: 'group', mode: 'none', children: [leaf({ values: ['a'] })] }],
        },
      ],
    });
    expect(depth(nested)).toBe(3);
    expect(depth(nested)).toBeLessThanOrEqual(MAX_GROUP_DEPTH);
  });
});

describe('the form of a rule', () => {
  const rs = ruleset();
  const filled = (editing: ReturnType<typeof rule> | null = null) => {
    const f = ruleForm(() => rs, editing, editing?.ref ?? null);
    if (!editing) {
      f.controls.ref.setValue('cab-rides');
      f.controls.category.setValue('food');
      addWord(f.controls.when.controls.children.at(0) as ReturnType<typeof leafForm>, 'uber');
    }
    return f;
  };

  it('starts a new rule at the next free order, in the first category, with one empty test', () => {
    const f = ruleForm(() => rs, null, null);
    expect(f.getRawValue()).toMatchObject({
      ref: '',
      priority: 30,
      category: '',
      refund_eligible: false,
    });
    expect(f.valid).toBe(false); // no name, no category, no word
    expect(problemOf(f.controls.category)).toBe('Choose a category.');
  });

  it('is valid when named, with a free order and a word, and gives the rule', () => {
    const f = filled();
    expect(f.valid).toBe(true);
    expect(ruleOf(f)).toEqual({
      ref: 'cab-rides',
      priority: 30,
      when: { op: 'contains_word', field: 'narration', value: 'uber' },
      category: 'food',
      refund_eligible: false,
    });
  });

  it('refuses a name or order another rule has, but not its own', () => {
    const f = filled();
    f.controls.ref.setValue('swiggy');
    expect(problemOf(f.controls.ref)).toBe('Another rule is called swiggy.');
    f.controls.ref.setValue('Swiggy 2');
    expect(problemOf(f.controls.ref)).toMatch(/lower-case/);
    f.controls.priority.setValue(10);
    expect(problemOf(f.controls.priority)).toBe('10 is the order of another rule.');
    f.controls.priority.setValue(0);
    expect(problemOf(f.controls.priority)).toMatch(/whole number/);
    f.controls.priority.setValue(null);
    expect(problemOf(f.controls.priority)).toMatch(/whole number/);
    const own = filled(rs.rules[0]);
    expect(own.valid).toBe(true);
    expect(ruleOf(own)).toEqual(rs.rules[0]);
  });

  it('refuses a category the draft lacks and a refund for a category that is not an expense', () => {
    const f = filled();
    f.controls.category.setValue('dining');
    expect(problemOf(f.controls.category)).toBe("The draft has no category 'dining'.");
    const withIncome = ruleset({
      categories: [category('food'), category('salary', 'Salary', { kind: 'income' })],
    });
    const g = ruleForm(() => withIncome, null, null);
    g.controls.category.setValue('salary');
    g.controls.refund_eligible.setValue(true);
    expect(problemOf(g)).toBeNull();
    expect(g.errors?.['refund']).toMatch(/expense/);
  });

  it('opens a rule as it is, with its words in one row', () => {
    const when: Condition = {
      op: 'all',
      items: [
        {
          op: 'any',
          items: [
            { op: 'contains_word', field: 'narration', value: 'uber' },
            { op: 'contains_word', field: 'narration', value: 'ola' },
          ],
        },
        { op: 'equals', field: 'direction', value: 'debit' },
      ],
    };
    const r = rule('cab', 25, { when, category: 'transport' });
    const f = ruleForm(() => rs, r, 'cab');
    expect(f.controls.when.controls.children.length).toBe(2);
    expect(ruleOf(f)).toEqual(r);
  });

  it('saves a rule that needs all of its tests unchanged when it is opened and saved as it is', () => {
    const word = (value: string): Condition => ({ op: 'contains_word', field: 'narration', value });
    const shapes: Condition[] = [
      { op: 'all', items: [word('uber'), word('ola')] },
      {
        op: 'all',
        items: [{ op: 'equals', field: 'direction', value: 'debit' }, word('uber'), word('ola')],
      },
      { op: 'any', items: [{ op: 'all', items: [word('uber'), word('ola')] }, word('rapido')] },
      { op: 'not', item: { op: 'all', items: [word('uber'), word('ola')] } },
    ];
    for (const when of shapes) {
      const r = rule('cab', 25, { when, category: 'transport' });
      expect(ruleOf(ruleForm(() => rs, r, 'cab'))).toEqual(r);
    }
  });
});

describe('where a refusal belongs', () => {
  it('reads the place from the path the API names', () => {
    expect(placeOf("rules.2.category: unknown category 'dining'")).toBe('category');
    expect(placeOf('rules.0.priority: priority 10 is used by x')).toBe('priority');
    expect(placeOf('rules.4.when.items.1.value: text has no letters or digits')).toBe('when');
    expect(placeOf('rules.1.ref: duplicate rule')).toBe('ref');
    expect(placeOf('categories.0.key: String should match pattern')).toBe('form');
    expect(placeOf('Value error, duplicate category')).toBe('form');
  });
});
