import { Dialog } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Observable } from 'rxjs';
import { AccountsService } from '../../accounts.service';
import { refusalOr } from '../../api-error';
import { Rule, Run } from '../../models/rules';
import { RulesService } from '../../rules.service';
import { Badge } from '../../shared/badge';
import { formatIsoDate } from '../../shared/date';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { EmptyState } from '../../shared/empty-state';
import { LoadFailure } from '../../shared/load-failure';
import { Snackbar } from '../../shared/snackbar';
import { Part, describe } from './condition';
import { changeCount } from './ruleset-edit';
import { RuleDialog, RuleDialogData } from './rule-dialog';
import { RunProgress } from './run-progress';

type Mark = 'added' | 'changed' | 'removed' | 'same';

interface Row {
  mark: Mark;
  rule: Rule;
}

// Rules in use show first a few of them; the rest are one press away.
const SHOWN = 5;

type Tab = 'in-use' | 'draft';
const TABS: readonly { key: Tab; label: string }[] = [
  { key: 'in-use', label: 'In use' },
  { key: 'draft', label: 'Draft' },
];

const MARK_WORD: Record<Mark, string> = {
  added: 'Added',
  changed: 'Changed',
  removed: 'Removed',
  same: '',
};
const MARK_SIGN: Record<Mark, string> = { added: '+', changed: '~', removed: '−', same: '' };

// The rules in use and, beside them, the one draft they are changed in. A rule in use is never edited: Change copies it into
// the draft. Nothing counts until the draft is previewed and applied.
@Component({
  selector: 'app-rules',
  imports: [RouterLink, Badge, EmptyState, LoadFailure, RunProgress],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './rules.scss',
  templateUrl: './rules.html',
})
export class Rules implements OnInit {
  protected readonly svc = inject(RulesService);
  private readonly accounts = inject(AccountsService);
  private readonly dialog = inject(Dialog);
  private readonly router = inject(Router);
  private readonly snack = inject(Snackbar);

  protected readonly tabs = TABS;
  // The view is in the address (`?view=draft`), so coming back from Preview or History lands on the draft.
  protected readonly tab = signal<Tab>(
    inject(ActivatedRoute).snapshot.queryParamMap.get('view') === 'draft' ? 'draft' : 'in-use',
  );

  protected readonly showAllInUse = signal(false);
  protected readonly showAllDraft = signal(false);
  protected readonly confirmDiscard = signal(false);
  protected readonly busy = signal(false);
  protected readonly problem = signal('');

  // An apply or undo that a job is walking, which may have been started before this page was opened.
  protected readonly walking = computed(() => {
    const r = this.svc.status()?.run;
    return r && (r.state === 'running' || r.state === 'pending') ? r.id : null;
  });

  // Nothing was ever applied and the rules in use are the ones imported from categories.yaml: the stored rows follow that
  // file, so they are on these rules even though no apply says so.
  protected readonly inSync = computed(() => {
    const s = this.svc.status();
    return !s || s.in_sync || (s.applied_id === null && s.active?.source === 'seed');
  });
  protected readonly inUse = computed(() => {
    const rules = this.svc.active()?.ruleset.rules ?? [];
    return this.showAllInUse() ? rules : rules.slice(0, SHOWN);
  });
  protected readonly inUseCount = computed(() => this.svc.active()?.ruleset.rules.length ?? 0);

  protected readonly changeCount = computed(() => {
    const d = this.svc.changes();
    return d ? changeCount(d) : 0;
  });

  protected readonly rows = computed<Row[]>(() => {
    const d = this.svc.changes();
    const draft = this.svc.draft();
    if (!d || !draft) return [];
    const mark = new Map<string, Mark>();
    d.added.forEach((r) => mark.set(r.ref, 'added'));
    d.changed.forEach((c) => mark.set(c.after.ref, 'changed'));
    const kept = this.showAllDraft()
      ? draft.ruleset.rules
      : draft.ruleset.rules.filter((r) => mark.has(r.ref));
    const rows: Row[] = [
      ...kept.map((rule) => ({ mark: mark.get(rule.ref) ?? ('same' as Mark), rule })),
      ...d.removed.map((rule) => ({ mark: 'removed' as Mark, rule })),
    ];
    return rows.sort((a, b) => a.rule.priority - b.rule.priority);
  });
  protected readonly unchanged = computed(() => {
    const d = this.svc.changes();
    const n = this.svc.draft()?.ruleset.rules.length ?? 0;
    return d ? n - d.added.length - d.changed.length : 0;
  });
  protected readonly newCategories = computed(() => this.svc.changes()?.categories.added ?? []);

  protected readonly markWord = MARK_WORD;
  protected readonly markSign = MARK_SIGN;

  ngOnInit() {
    this.svc.load();
    if (this.accounts.accounts().length === 0) this.accounts.load();
  }

  protected day(iso: string | null): string {
    return iso ? formatIsoDate(iso.slice(0, 10)) : '';
  }

  protected label(key: string): string {
    const cats = (this.svc.draft() ?? this.svc.active())?.ruleset.categories ?? [];
    return cats.find((c) => c.key === key)?.label ?? key;
  }

  protected words(rule: Rule): Part[] {
    const name = (id: number) =>
      this.accounts.accounts().find((a) => a.id === id)?.name ?? `account ${id}`;
    return describe(rule.when, name);
  }

  protected show(key: Tab) {
    this.tab.set(key);
  }

  // What is waiting in the draft, for the chip: the changes it holds. Nothing is waiting on the rules in use.
  protected tabCount(key: Tab): number {
    return key === 'draft' ? this.changeCount() : 0;
  }

  protected add(opener: HTMLElement) {
    this.open({ rule: null, editing: null }, opener);
  }

  // The draft's version of a rule when it has one, so a change made earlier is not lost.
  protected change(rule: Rule, opener: HTMLElement) {
    const mine = this.svc.draft()?.ruleset.rules.find((r) => r.ref === rule.ref);
    this.open({ rule: mine ?? rule, editing: rule.ref }, opener);
  }

  protected edit(rule: Rule, opener: HTMLElement) {
    this.open({ rule, editing: rule.ref }, opener);
  }

  private open(data: RuleDialogData, opener: HTMLElement) {
    this.problem.set('');
    this.dialog
      .open<boolean>(RuleDialog, { ...FRAME_CONFIG, data, restoreFocus: opener })
      .closed.subscribe((saved) => {
        if (saved) this.tab.set('draft');
      });
  }

  protected remove(rule: Rule) {
    this.run(this.svc.removeRule(rule.ref), 'Removed from the draft.');
  }

  protected putBack(rule: Rule) {
    this.run(this.svc.putBack(rule.ref), `${rule.ref} put back.`);
  }

  private run(call: Observable<unknown>, done: string) {
    this.problem.set('');
    this.busy.set(true);
    call.subscribe({
      next: () => {
        this.busy.set(false);
        this.snack.show(done);
      },
      error: (e: unknown) => {
        this.busy.set(false);
        this.problem.set(refusalOr(e, 'That did not save. Try again.'));
      },
    });
  }

  protected discard() {
    this.confirmDiscard.set(false);
    this.run(this.svc.discardDraft(), 'Draft discarded.');
  }

  protected applyEnded(r: Run) {
    this.svc.load(true);
    this.snack.show(
      r.state === 'completed'
        ? 'Done.'
        : 'It stopped before it finished. You can continue it in History.',
    );
  }

  protected preview(scope: 'draft' | 'active' = 'draft') {
    if (this.busy()) return;
    this.problem.set('');
    this.busy.set(true);
    this.svc.preview(scope).subscribe({
      next: (p) => {
        this.busy.set(false);
        void this.router.navigate(['/rules', 'preview', p.run.id]);
      },
      error: (e: unknown) => {
        this.busy.set(false);
        this.problem.set(refusalOr(e, 'The preview did not run. Try again.'));
      },
    });
  }
}
