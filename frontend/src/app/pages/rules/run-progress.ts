import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { refusalOr } from '../../api-error';
import { Run } from '../../models/rules';
import { RulesService } from '../../rules.service';

export const POLL_MS = 1000;
const number = new Intl.NumberFormat('en-IN');
const FINAL = ['completed', 'failed', 'cancelled', 'undone', 'partially_undone'];

// "about 20 s left" or "about 3 min left", from the rate so far. Nothing until there is a rate to go by.
export function remaining(
  seen: number,
  total: number | null,
  startedMs: number,
  nowMs: number,
): string | null {
  const elapsed = (nowMs - startedMs) / 1000;
  if (total === null || seen <= 0 || seen >= total || elapsed < 3) return null;
  const seconds = Math.ceil((elapsed * (total - seen)) / seen);
  return seconds < 90 ? `about ${seconds} s left` : `about ${Math.ceil(seconds / 60)} min left`;
}

// An apply or undo that a job is walking: how many transactions it has been through, and a way to stop it. It reads the
// run itself, so it is right after a reload and when the app was restarted meanwhile. It says nothing about the end: the
// page that holds it is told, and words the outcome.
@Component({
  selector: 'app-run-progress',
  imports: [RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './run-progress.scss',
  templateUrl: './run-progress.html',
})
export class RunProgress implements OnInit {
  private readonly svc = inject(RulesService);

  readonly runId = input.required<number>();
  readonly finished = output<Run>();

  protected readonly run = signal<Run | null>(null);
  protected readonly total = signal<number | null>(null);
  protected readonly stopping = signal(false);
  protected readonly problem = signal('');

  private timer: ReturnType<typeof setTimeout> | null = null;
  private gone = false;

  constructor() {
    inject(DestroyRef).onDestroy(() => {
      this.gone = true;
      if (this.timer) clearTimeout(this.timer);
    });
  }

  ngOnInit() {
    this.read();
  }

  private read() {
    this.svc.run(this.runId()).subscribe({
      next: (r) => {
        if (this.gone) return;
        if (this.total() === null && this.run() === null) this.findTotal(r);
        this.run.set(r);
        if (FINAL.includes(r.state)) this.finished.emit(r);
        else this.timer = setTimeout(() => this.read(), POLL_MS);
      },
      error: () => {
        if (!this.gone) this.timer = setTimeout(() => this.read(), POLL_MS * 3);
      },
    });
  }

  // What the run is counted against: the rows its preview went through, or for an undo the rows the apply changed.
  private findTotal(r: Run) {
    const basis = r.kind === 'undo' ? r.undoes_run_id : r.dry_run_id;
    if (basis === null) return;
    this.svc.run(basis).subscribe({
      next: (b) => {
        if (!this.gone) this.total.set(r.kind === 'undo' ? b.rows_changed : b.rows_seen);
      },
      error: () => undefined,
    });
  }

  protected percent(r: Run): number {
    const t = this.total();
    return t ? Math.min(100, Math.round((r.rows_seen * 100) / t)) : 0;
  }

  protected count(r: Run): string {
    const t = this.total();
    const what = r.kind === 'undo' ? 'put back' : 'changed';
    const seen = number.format(r.rows_seen);
    return t === null
      ? `${seen} transactions checked · ${number.format(r.rows_changed)} ${what} so far`
      : `${seen} of ${number.format(t)} transactions checked · ${number.format(r.rows_changed)} ${what} so far`;
  }

  protected left(r: Run): string | null {
    return r.started_at
      ? remaining(r.rows_seen, this.total(), Date.parse(r.started_at), Date.now())
      : null;
  }

  protected stop() {
    if (this.stopping()) return;
    this.stopping.set(true);
    this.problem.set('');
    this.svc.cancel(this.runId()).subscribe({
      next: (r) => {
        this.stopping.set(false);
        this.run.set(r);
        if (FINAL.includes(r.state)) this.finished.emit(r);
      },
      error: (e: unknown) => {
        this.stopping.set(false);
        this.problem.set(refusalOr(e, 'That did not stop. Try again.'));
      },
    });
  }
}
