import { Change } from '../../models/rules';

// Who decided a change, for the lists in Preview and History: the rule's name when the log has it.
export function decidedBy(c: Change): string {
  switch (c.via) {
    case 'rule':
      return c.rule ?? 'a rule';
    case 'refund':
      return c.rule ? `the refund rule, from ${c.rule}` : 'the refund rule';
    case 'confirmed_transfer':
      return 'a confirmed transfer';
    default:
      return 'no rule';
  }
}
