import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { Observable } from 'rxjs';
import { refusalOr } from '../../api-error';
import { Change, Outcome, Run, RunState, RulesetInfo } from '../../models/rules';
import { RulesService } from '../../rules.service';
import { Callout } from '../../shared/callout';
import { Badge, BadgeTone } from '../../shared/badge';
import { formatIsoDate } from '../../shared/date';
import { LoadFailure } from '../../shared/load-failure';
import { Snackbar } from '../../shared/snackbar';
import { decidedBy } from './change-label';
import { RunProgress } from './run-progress';

type Load = 'loading' | 'ready' | 'error';

const STATE: Record<RunState, { word: string; tone: BadgeTone }> = {
  pending: { word: 'Waiting', tone: 'neutral' },
  running: { word: 'Running', tone: 'accent' },
  completed: { word: 'Done', tone: 'healthy' },
  failed: { word: 'Stopped', tone: 'expense' },
  cancelled: { word: 'Cancelled', tone: 'expense' },
  undone: { word: 'Undone', tone: 'neutral' },
  partially_undone: { word: 'Partly undone', tone: 'warn' },
};

const SOURCE: Record<RulesetInfo['source'], string> = {
  seed: 'Imported from categories.yaml',
  user: 'You',
  ai: 'Suggested by the assistant',
};

// Applied changes, newest first, with what each did and the way back; and the earlier versions, to copy into the draft.
@Component({
  selector: 'app-rules-history',
  imports: [Callout, RouterLink, Badge, LoadFailure, RunProgress],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './history.scss',
  templateUrl: './history.html',
})
export class RulesHistory implements OnInit {
  protected readonly svc = inject(RulesService);
  private readonly router = inject(Router);
  private readonly snack = inject(Snackbar);

  protected readonly load = signal<Load>('loading');
  protected readonly runs = signal<Run[]>([]);
  protected readonly busyId = signal<number | null>(null);
  protected readonly following = signal<number | null>(null); // a run that a job is still walking
  protected readonly busy = computed(() => this.busyId() !== null || this.following() !== null);
  protected readonly problem = signal('');
  // The run whose undo is being asked about, and what the answer is so far.
  protected readonly undoing = signal<number | null>(null);
  protected readonly reactivate = signal(true);
  // The run whose changes or conflicts are open.
  protected readonly open = signal<{ id: number; what: 'changes' | 'conflicts' } | null>(null);
  protected readonly changes = signal<Change[]>([]);
  protected readonly next = signal<number | null>(null);
  protected readonly conflicts = signal<number[]>([]);
  protected readonly drawerFailed = signal(false);

  protected readonly state = STATE;
  protected readonly decidedBy = decidedBy;
  protected readonly draftOpen = computed(() => this.svc.draft() !== null);
  protected readonly stopped = computed(() =>
    this.following() !== null
      ? null
      : (this.runs().find((r) => r.state === 'failed' || r.state === 'cancelled') ?? null),
  );
  protected readonly earlier = computed(() =>
    (this.svc.status()?.rulesets ?? []).filter((r) => r.state !== 'draft'),
  );

  ngOnInit() {
    this.svc.load();
    this.fetch();
  }

  protected fetch(quiet = false) {
    if (!quiet) this.load.set('loading');
    this.svc.runs().subscribe({
      next: (runs) => {
        this.runs.set(runs.filter((r) => r.kind !== 'dry_run'));
        this.load.set('ready');
        // A page opened while a job is walking a run picks it up.
        if (this.following() === null) {
          this.following.set(
            runs.find((r) => r.state === 'running' && r.kind !== 'dry_run')?.id ?? null,
          );
        }
      },
      error: () => {
        if (!quiet) this.load.set('error');
      },
    });
  }

  protected version(run: Run): number | string {
    return this.svc.status()?.rulesets.find((r) => r.id === run.ruleset_id)?.version ?? '—';
  }

  protected what(run: Run): string {
    return run.kind === 'undo' ? 'Undo of an apply' : 'Apply';
  }

  protected day(iso: string | null): string {
    return iso ? formatIsoDate(iso.slice(0, 10)) : '—';
  }

  protected used(i: RulesetInfo): string {
    return `${i.activated_at ? this.day(i.activated_at) : '—'} to ${i.retired_at ? this.day(i.retired_at) : 'now'}`;
  }

  protected made(i: RulesetInfo): string {
    return SOURCE[i.source];
  }

  protected label(key: string | null): string {
    if (key === null) return 'No category';
    const cats = (this.svc.draft() ?? this.svc.active())?.ruleset.categories ?? [];
    return cats.find((c) => c.key === key)?.label ?? key;
  }

  protected canUndo(r: Run): boolean {
    return (
      r.kind === 'apply' &&
      (r.state === 'completed' || r.state === 'failed' || r.state === 'cancelled')
    );
  }

  protected canResume(r: Run): boolean {
    return r.state === 'failed' || r.state === 'cancelled';
  }

  protected isOpen(r: Run, what: 'changes' | 'conflicts'): boolean {
    const o = this.open();
    return o?.id === r.id && o.what === what;
  }

  protected toggle(r: Run, what: 'changes' | 'conflicts') {
    if (this.isOpen(r, what)) {
      this.open.set(null);
      return;
    }
    this.open.set({ id: r.id, what });
    this.changes.set([]);
    this.next.set(null);
    this.conflicts.set([]);
    this.more(r.id, what);
  }

  protected more(id: number, what: 'changes' | 'conflicts') {
    this.drawerFailed.set(false);
    if (what === 'conflicts') {
      this.svc.conflicts(id).subscribe({
        next: (ids) => this.conflicts.set(ids),
        error: () => this.drawerFailed.set(true),
      });
      return;
    }
    this.svc.changesOf(id, this.next() ?? 0).subscribe({
      next: (page) => {
        this.changes.update((c) => [...c, ...page.items]);
        this.next.set(page.next_after);
      },
      error: () => this.drawerFailed.set(true),
    });
  }

  protected askUndo(r: Run) {
    this.reactivate.set(r.from_ruleset_id !== r.ruleset_id);
    this.undoing.set(r.id);
  }

  protected undo(r: Run) {
    this.finish(r, this.svc.undo(r.id, this.reactivate()), 'Undone.');
    this.undoing.set(null);
  }

  protected resume(r: Run) {
    this.finish(r, this.svc.resume(r.id), 'Finished.');
  }

  private finish(r: Run, call: Observable<Outcome>, done: string) {
    if (this.busyId() !== null) return;
    this.problem.set('');
    this.busyId.set(r.id);
    call.subscribe({
      next: (o) => {
        this.busyId.set(null);
        if (o.run.state === 'running') {
          this.following.set(o.run.id);
          this.fetch(true);
          return;
        }
        this.snack.show(o.stale > 0 ? `${done} ${o.stale} left as you set them.` : done);
        this.fetch(true);
      },
      error: (e: unknown) => {
        this.busyId.set(null);
        this.problem.set(refusalOr(e, 'That did not finish. Try again.'));
        this.fetch(true);
      },
    });
  }

  // The job walking a run has ended: say how, and read the list again.
  protected ended(r: Run) {
    this.following.set(null);
    this.svc.load(true);
    this.snack.show(
      r.state === 'failed' || r.state === 'cancelled'
        ? 'It stopped before it finished. You can continue it below.'
        : r.kind === 'undo'
          ? 'Undone.'
          : 'Finished.',
    );
    this.fetch(true);
  }

  // Copy an earlier version into the draft, then go to it. Refused while a draft is open.
  protected copy(i: RulesetInfo) {
    this.problem.set('');
    this.svc.draftFrom(i.id).subscribe({
      next: () => void this.router.navigate(['/rules'], { queryParams: { view: 'draft' } }),
      error: (e: unknown) => this.problem.set(refusalOr(e, 'That did not copy. Try again.')),
    });
  }
}
