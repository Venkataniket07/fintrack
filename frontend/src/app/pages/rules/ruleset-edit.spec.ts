import { category, rule, ruleset } from '../../testing/rules-fixture';
import {
  changeCount,
  diff,
  nextPriority,
  priorityTaken,
  refTaken,
  withCategory,
  withRule,
  withoutRule,
} from './ruleset-edit';

describe('comparing a draft with the rules in use', () => {
  it('finds nothing when they are the same', () => {
    const d = diff(ruleset(), ruleset());
    expect(changeCount(d)).toBe(0);
  });

  it('finds an added, a changed and a removed rule by name', () => {
    const active = ruleset();
    const draft = ruleset({
      rules: [
        rule('swiggy', 10, { category: 'transport' }),
        rule('uber', 25, { category: 'transport' }),
      ],
    });
    const d = diff(active, draft);
    expect(d.added.map((r) => r.ref)).toEqual(['uber']);
    expect(d.changed.map((c) => [c.before.category, c.after.category])).toEqual([
      ['food', 'transport'],
    ]);
    expect(d.removed.map((r) => r.ref)).toEqual(['bigbasket']);
    expect(changeCount(d)).toBe(3);
  });

  it('counts a changed order or condition, and a renamed rule as a removal and an addition', () => {
    const active = ruleset();
    expect(
      diff(
        active,
        ruleset({ rules: [rule('swiggy', 15), rule('bigbasket', 20, { category: 'groceries' })] }),
      ).changed,
    ).toHaveLength(1);
    const renamed = diff(
      active,
      ruleset({ rules: [rule('swiggy-2', 10), rule('bigbasket', 20, { category: 'groceries' })] }),
    );
    expect([renamed.added.length, renamed.removed.length]).toEqual([1, 1]);
  });

  it('finds categories added or taken away', () => {
    const d = diff(ruleset(), ruleset({ categories: [category('food'), category('dining')] }));
    expect(d.categories.added.map((c) => c.key)).toEqual(['dining']);
    expect(d.categories.removed.map((c) => c.key)).toEqual(['groceries', 'transport']);
  });
});

describe('editing a ruleset', () => {
  it('adds a rule in order, and a saved one takes the place of the rule it was opened from, renamed or not', () => {
    const rs = ruleset();
    expect(withRule(rs, rule('uber', 15), null).rules.map((r) => r.ref)).toEqual([
      'swiggy',
      'uber',
      'bigbasket',
    ]);
    const renamed = withRule(rs, rule('zomato', 10), 'swiggy');
    expect(renamed.rules.map((r) => r.ref)).toEqual(['zomato', 'bigbasket']);
    expect(rs.rules.map((r) => r.ref)).toEqual(['swiggy', 'bigbasket']); // the original is not changed
  });

  it('removes a rule and adds a category without touching the rest', () => {
    const rs = ruleset();
    expect(withoutRule(rs, 'swiggy').rules.map((r) => r.ref)).toEqual(['bigbasket']);
    expect(withCategory(rs, category('dining')).categories.map((c) => c.key)).toEqual([
      'food',
      'groceries',
      'transport',
      'dining',
    ]);
  });

  it('suggests the next free order after the last rule', () => {
    expect(nextPriority(ruleset())).toBe(30);
    expect(nextPriority(ruleset({ rules: [] }))).toBe(10);
    expect(nextPriority(ruleset({ rules: [rule('a', 25)] }))).toBe(30);
  });

  it('says an order or name is taken only by another rule', () => {
    const rs = ruleset();
    expect(priorityTaken(rs, 10, null)).toBe(true);
    expect(priorityTaken(rs, 10, 'swiggy')).toBe(false);
    expect(priorityTaken(rs, 11, null)).toBe(false);
    expect(refTaken(rs, 'swiggy', null)).toBe(true);
    expect(refTaken(rs, 'swiggy', 'swiggy')).toBe(false);
  });
});
