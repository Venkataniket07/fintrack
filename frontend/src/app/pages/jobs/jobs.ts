import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { Observable } from 'rxjs';
import { refusalOr } from '../../api-error';
import { JobsService } from '../../jobs.service';
import { Job, JobDetail, JobList, JobProgress, JobState } from '../../models/jobs';
import { Badge, BadgeTone } from '../../shared/badge';
import { instant } from '../../shared/date';
import { Dropdown } from '../../shared/dropdown';
import { LoadFailure } from '../../shared/load-failure';

type Load = 'loading' | 'ready' | 'error';

export const STATE_LABEL: Record<JobState, string> = {
  queued: 'Waiting',
  running: 'Running',
  succeeded: 'Done',
  cancelled: 'Stopped',
  dead: 'Gave up',
};
const TONE: Record<JobState, BadgeTone> = {
  queued: 'neutral',
  running: 'accent',
  succeeded: 'income',
  cancelled: 'neutral',
  dead: 'expense',
};
// What the counts above the list are called, in the order they are shown.
const COUNTS: { state: JobState | null; label: string }[] = [
  { state: null, label: 'All, last 30 days' },
  { state: 'running', label: 'Running' },
  { state: 'queued', label: 'Waiting' },
  { state: 'dead', label: 'Gave up' },
  { state: 'succeeded', label: 'Done' },
  { state: 'cancelled', label: 'Stopped' },
];
export const KINDS: { value: string; label: string }[] = [
  { value: 'rules.run', label: 'Applying rules' },
  { value: 'import.after', label: 'After an import' },
  { value: 'import.undo_hooks', label: 'After an undo' },
  { value: 'jobs.prune', label: 'Housekeeping' },
];
export const BUSY_MS = 3000; // while something is waiting or running
export const IDLE_MS = 15000;
const number = new Intl.NumberFormat('en-IN');

// The background work: what ran, what is waiting and what gave up. Nothing here changes a transaction by itself.
@Component({
  selector: 'app-jobs',
  imports: [RouterLink, Badge, Dropdown, LoadFailure],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './jobs.scss',
  templateUrl: './jobs.html',
})
export class Jobs implements OnInit {
  private readonly svc = inject(JobsService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly load = signal<Load>('loading');
  protected readonly list = signal<JobList | null>(null);
  protected readonly state = signal<JobState | null>(null);
  protected readonly kind = signal('');
  protected readonly picked = signal<number | null>(null);
  protected readonly detail = signal<JobDetail | null>(null);
  protected readonly asking = signal(false);
  protected readonly busy = signal(false);
  protected readonly problem = signal('');

  protected readonly counts = COUNTS;
  protected readonly kinds = KINDS;
  protected readonly stateLabel = STATE_LABEL;
  protected readonly heading = computed(() => {
    const s = this.state();
    return s ? STATE_LABEL[s] : 'All jobs';
  });
  protected readonly nothingYet = computed(() => this.list()?.counts.all === 0);

  private timer: ReturnType<typeof setTimeout> | null = null;

  ngOnInit() {
    this.fetch();
    this.destroyRef.onDestroy(() => {
      if (this.timer) clearTimeout(this.timer);
    });
  }

  protected fetch(quiet = false) {
    if (this.timer) clearTimeout(this.timer);
    if (!quiet) this.load.set('loading');
    this.svc.list(this.state(), this.kind() || null).subscribe({
      next: (l) => {
        this.list.set(l);
        this.load.set('ready');
        const first = l.jobs[0];
        if (this.picked() === null && first) this.pick(first);
        else this.refreshDetail();
        this.schedule(l);
      },
      error: () => {
        if (!quiet) this.load.set('error');
        this.schedule(null);
      },
    });
  }

  private schedule(l: JobList | null) {
    const active = l ? l.counts.queued + l.counts.running > 0 : false;
    this.timer = setTimeout(() => this.fetch(true), active ? BUSY_MS : IDLE_MS);
  }

  protected show(state: JobState | null) {
    this.state.set(state);
    this.fetch(true);
  }

  protected onKind(event: Event) {
    this.kind.set((event.target as HTMLSelectElement).value);
    this.fetch(true);
  }

  protected pick(job: Job) {
    if (this.picked() !== job.id) {
      this.asking.set(false);
      this.problem.set('');
      this.detail.set(null);
    }
    this.picked.set(job.id);
    this.refreshDetail();
  }

  private refreshDetail() {
    const id = this.picked();
    if (id === null) return;
    this.svc.detail(id).subscribe({
      next: (d) => {
        if (this.picked() === id) this.detail.set(d);
      },
      error: () => undefined,
    });
  }

  protected askStop() {
    this.asking.set(true);
  }

  protected stop(id: number) {
    this.act(this.svc.cancel(id), 'That did not stop. Try again.');
  }

  protected again(id: number) {
    this.act(this.svc.retry(id), 'That did not start again. Try again.');
  }

  private act(call: Observable<JobDetail>, fallback: string) {
    if (this.busy()) return;
    this.busy.set(true);
    this.problem.set('');
    this.asking.set(false);
    call.subscribe({
      next: (d) => {
        this.busy.set(false);
        this.detail.set(d);
        this.fetch(true);
      },
      error: (e: unknown) => {
        this.busy.set(false);
        this.problem.set(refusalOr(e, fallback));
        this.fetch(true);
      },
    });
  }

  protected tone(s: JobState): BadgeTone {
    return TONE[s];
  }

  protected when(at: string | null): string {
    return at ? instant(at) : '—';
  }

  protected percent(p: JobProgress): number {
    return p.total ? Math.min(100, Math.round((p.done * 100) / p.total)) : 0;
  }

  protected progressText(p: JobProgress): string {
    return p.total === null
      ? `${number.format(p.done)} ${p.unit}`
      : `${number.format(p.done)} of ${number.format(p.total)} ${p.unit}`;
  }

  // A job that failed and waits to try again says until when.
  protected waiting(j: Job): string | null {
    if (j.state !== 'queued' || j.attempts === 0 || Date.parse(j.run_after) <= Date.now())
      return null;
    return `Waits until ${instant(j.run_after)} to try again (the last try failed).`;
  }
}
