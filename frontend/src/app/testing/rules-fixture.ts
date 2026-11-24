import {
  Rule,
  RuleCategory,
  Run,
  RulesStatus,
  Ruleset,
  RulesetFull,
  RulesetInfo,
} from '../models/rules';

export const category = (
  key: string,
  label = key,
  over: Partial<RuleCategory> = {},
): RuleCategory => ({
  key,
  label,
  kind: 'expense',
  exclude_from_spend: false,
  ...over,
});

export const rule = (ref: string, priority: number, over: Partial<Rule> = {}): Rule => ({
  ref,
  priority,
  when: { op: 'contains_word', field: 'narration', value: ref },
  category: 'food',
  refund_eligible: false,
  ...over,
});

export const ruleset = (over: Partial<Ruleset> = {}): Ruleset => ({
  categories: [
    category('food', 'Food'),
    category('groceries', 'Groceries'),
    category('transport', 'Transport'),
  ],
  rules: [rule('swiggy', 10), rule('bigbasket', 20, { category: 'groceries' })],
  refund_category: null,
  ...over,
});

export const info = (
  id: number,
  state: RulesetInfo['state'],
  over: Partial<RulesetInfo> = {},
): RulesetInfo => ({
  id,
  version: id,
  parent_version: state === 'draft' ? id - 1 : null,
  state,
  source: 'user',
  revision: 1,
  checksum: 'c'.repeat(64),
  note: null,
  created_at: '2026-11-12T09:00:00',
  activated_at: state === 'draft' ? null : '2026-11-12T09:10:00',
  retired_at: state === 'retired' ? '2026-11-13T09:10:00' : null,
  ...over,
});

export const full = (i: RulesetInfo, rs: Ruleset = ruleset()): RulesetFull => ({
  info: i,
  ruleset: rs,
});

export const status = (over: Partial<RulesStatus> = {}): RulesStatus => ({
  active: info(3, 'active'),
  applied_id: 3,
  in_sync: true,
  run: null,
  apply_enabled: false,
  rulesets: [info(3, 'active')],
  ...over,
});

export const run = (id: number, over: Partial<Run> = {}): Run => ({
  id,
  kind: 'dry_run',
  state: 'completed',
  ruleset_id: 4,
  from_ruleset_id: 3,
  dry_run_id: null,
  undoes_run_id: null,
  cursor_txn_id: null,
  aggregate_only: false,
  rows_seen: 200,
  rows_changed: 12,
  skipped_manual: 3,
  stale: 0,
  error: null,
  created_at: '2026-11-24T11:00:00',
  started_at: '2026-11-24T11:00:00',
  finished_at: '2026-11-24T11:00:01',
  expires_at: '2026-11-24T11:30:00',
  summary: { moves: [['none', 'food', 12]], unknown_key_rows: 0 },
  ...over,
});
