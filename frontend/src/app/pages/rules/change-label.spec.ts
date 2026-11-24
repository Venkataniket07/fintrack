import { Change } from '../../models/rules';
import { decidedBy } from './change-label';

function change(over: Partial<Change>): Change {
  return {
    txn_id: 1,
    before_key: null,
    before_source: 'none',
    after_key: 'food',
    after_source: 'rule',
    rule_id: 1,
    rule: 'swiggy',
    via: 'rule',
    ...over,
  };
}

describe('decidedBy', () => {
  it('names the rule that decided a change', () => {
    expect(decidedBy(change({}))).toBe('swiggy');
  });

  it('names the rule a refund matched', () => {
    expect(decidedBy(change({ via: 'refund', rule: 'food' }))).toBe('the refund rule, from food');
  });

  it('says so when a rule decided it but its name is not known', () => {
    expect(decidedBy(change({ rule: null }))).toBe('a rule');
    expect(decidedBy(change({ via: 'refund', rule: null }))).toBe('the refund rule');
  });

  it('says what else can decide a change', () => {
    expect(decidedBy(change({ via: 'confirmed_transfer', rule: null, rule_id: null }))).toBe(
      'a confirmed transfer',
    );
    expect(decidedBy(change({ via: 'none', rule: null, rule_id: null }))).toBe('no rule');
  });
});
