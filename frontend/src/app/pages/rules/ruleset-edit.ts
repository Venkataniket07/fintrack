import { Rule, RuleCategory, Ruleset } from '../../models/rules';

// What a draft changes from the rules in use, by the rule's name (`ref`). Renaming a rule is a removal and an addition.
export interface Diff {
  added: Rule[];
  changed: { before: Rule; after: Rule }[];
  removed: Rule[];
  categories: { added: RuleCategory[]; removed: RuleCategory[] };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export function diff(active: Ruleset, draft: Ruleset): Diff {
  const before = new Map(active.rules.map((r) => [r.ref, r]));
  const after = new Map(draft.rules.map((r) => [r.ref, r]));
  const keys = (rs: Ruleset) => new Set(rs.categories.map((c) => c.key));
  return {
    added: draft.rules.filter((r) => !before.has(r.ref)),
    changed: draft.rules.flatMap((r) => {
      const b = before.get(r.ref);
      return b && !same(b, r) ? [{ before: b, after: r }] : [];
    }),
    removed: active.rules.filter((r) => !after.has(r.ref)),
    categories: {
      added: draft.categories.filter((c) => !keys(active).has(c.key)),
      removed: active.categories.filter((c) => !keys(draft).has(c.key)),
    },
  };
}

export const changeCount = (d: Diff) =>
  d.added.length +
  d.changed.length +
  d.removed.length +
  d.categories.added.length +
  d.categories.removed.length;

const byOrder = (a: Rule, b: Rule) => a.priority - b.priority;

// A rule saved into a ruleset: it takes the place of `replaces` (the rule it was opened from, which may have been
// renamed), or is added.
export function withRule(rs: Ruleset, rule: Rule, replaces: string | null): Ruleset {
  const rest = rs.rules.filter((r) => r.ref !== (replaces ?? rule.ref));
  return { ...rs, rules: [...rest, rule].sort(byOrder) };
}

export function withoutRule(rs: Ruleset, ref: string): Ruleset {
  return { ...rs, rules: rs.rules.filter((r) => r.ref !== ref) };
}

export function withCategory(rs: Ruleset, category: RuleCategory): Ruleset {
  return { ...rs, categories: [...rs.categories, category] };
}

const STEP = 10;

// The first order a new rule can take that is free and after the last rule, so it is tried last.
export function nextPriority(rs: Ruleset): number {
  const top = rs.rules.reduce((m, r) => Math.max(m, r.priority), 0);
  return (Math.floor(top / STEP) + 1) * STEP;
}

// Whether an order is taken by another rule than the one being edited.
export function priorityTaken(rs: Ruleset, priority: number, editing: string | null): boolean {
  return rs.rules.some((r) => r.priority === priority && r.ref !== editing);
}

export function refTaken(rs: Ruleset, ref: string, editing: string | null): boolean {
  return rs.rules.some((r) => r.ref === ref && r.ref !== editing);
}
