// Mirrors /api/rules one-to-one.
export type RulesetState = 'draft' | 'active' | 'retired';
export type RunKind = 'dry_run' | 'apply' | 'undo';
export type RunState =
  'pending' | 'running' | 'completed' | 'failed' | 'cancelled' | 'undone' | 'partially_undone';

export interface RulesetInfo {
  id: number;
  version: number;
  parent_version: number | null;
  state: RulesetState;
  source: 'seed' | 'user' | 'ai';
  revision: number; // counts a draft's edits; an edit names the one it read
  checksum: string;
  note: string | null;
  created_at: string;
  activated_at: string | null;
  retired_at: string | null;
}

export interface Run {
  id: number;
  kind: RunKind;
  state: RunState;
  ruleset_id: number;
  from_ruleset_id: number | null;
  dry_run_id: number | null;
  undoes_run_id: number | null;
  cursor_txn_id: number | null;
  aggregate_only: boolean;
  rows_seen: number;
  rows_changed: number;
  skipped_manual: number;
  stale: number;
  error: string | null; // the kind of failure, never its text
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  expires_at: string | null;
  summary: {
    moves?: [string, string, number][];
    unknown_key_rows?: number;
    new_rows?: number;
  } | null;
}

export interface RulesStatus {
  active: RulesetInfo | null;
  applied_id: number | null;
  in_sync: boolean;
  run: Run | null;
  rulesets: RulesetInfo[]; // newest version first
}

// The language of a condition, as the API stores it. Text values are in the form `words` gives (lower case).
export type Leaf =
  | {
      op:
        | 'contains_word'
        | 'contains_phrase'
        | 'contains_substr'
        | 'equals'
        | 'starts_with'
        | 'gt'
        | 'gte'
        | 'lt'
        | 'lte';
      field: string;
      value: string | number;
    }
  | { op: 'in'; field: string; values: (string | number)[] }
  | { op: 'between'; field: string; low: string | number; high: string | number };
export type Condition =
  | { op: 'all'; items: Condition[] }
  | { op: 'any'; items: Condition[] }
  | { op: 'not'; item: Condition }
  | Leaf;

export interface RuleCategory {
  key: string;
  label: string;
  kind: 'income' | 'expense' | 'transfer' | 'investment';
  exclude_from_spend: boolean;
}

export interface Rule {
  ref: string;
  priority: number;
  when: Condition;
  category: string;
  refund_eligible: boolean;
}

export interface Ruleset {
  categories: RuleCategory[];
  rules: Rule[];
  refund_category: string | null;
}

export interface RulesetFull {
  info: RulesetInfo;
  ruleset: Ruleset;
}

export interface Activated {
  info: RulesetInfo;
  unknown_key_rows: number;
}

export interface Preview {
  run: Run;
  changed: number;
  skipped_manual: number;
  aggregate_only: boolean;
  moves: { from_key: string; to_key: string; rows: number }[];
  unknown_key_rows: number;
}

export interface Outcome {
  run: Run;
  applied: number;
  skipped_manual: number;
  stale: number;
  new_rows: number;
}

export interface Change {
  txn_id: number;
  before_key: string | null;
  before_source: string;
  after_key: string | null;
  after_source: string;
  rule_id: number | null;
  rule: string | null; // the rule's name
  via: 'rule' | 'refund' | 'confirmed_transfer' | 'none';
}

export interface Changes {
  items: Change[];
  next_after: number | null;
}
