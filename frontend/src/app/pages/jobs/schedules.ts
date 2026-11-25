import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { refusalOr } from '../../api-error';
import { JobsService } from '../../jobs.service';
import { Schedule } from '../../models/jobs';
import { instant } from '../../shared/date';
import { LoadFailure } from '../../shared/load-failure';

type Load = 'loading' | 'ready' | 'error';

const CATCH_UP: Record<Schedule['catch_up'], string> = {
  skip: 'Skip missed runs',
  run_once: 'Run once for the missed ones',
  run_bounded: 'Run the latest missed ones',
};

// Work the app starts by itself. A schedule can be switched off here; what it does and when is set in the code.
@Component({
  selector: 'app-job-schedules',
  imports: [RouterLink, LoadFailure],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './jobs.scss',
  templateUrl: './schedules.html',
})
export class JobSchedules implements OnInit {
  private readonly svc = inject(JobsService);

  protected readonly load = signal<Load>('loading');
  protected readonly items = signal<Schedule[]>([]);
  protected readonly problem = signal('');

  ngOnInit() {
    this.fetch();
  }

  protected fetch() {
    this.load.set('loading');
    this.svc.schedules().subscribe({
      next: (s) => {
        this.items.set(s);
        this.load.set('ready');
      },
      error: () => this.load.set('error'),
    });
  }

  // The box is put back by hand when the change is refused: the page's own value did not change, so the binding would
  // not touch it.
  protected switchTo(s: Schedule, box: HTMLInputElement) {
    this.problem.set('');
    this.svc.setSchedule(s.id, box.checked).subscribe({
      next: (done) => this.items.update((all) => all.map((x) => (x.id === done.id ? done : x))),
      error: (e: unknown) => {
        box.checked = s.enabled;
        this.problem.set(refusalOr(e, 'That did not change. Try again.'));
      },
    });
  }

  protected repeats(s: Schedule): string {
    if (s.kind === 'daily_at') return `Daily at ${s.daily_at}`;
    const n = s.interval_seconds ?? 0;
    if (n % 3600 === 0) return n === 3600 ? 'Every hour' : `Every ${n / 3600} hours`;
    if (n % 60 === 0) return n === 60 ? 'Every minute' : `Every ${n / 60} minutes`;
    return `Every ${n} seconds`;
  }

  protected missed(s: Schedule): string {
    return CATCH_UP[s.catch_up];
  }

  protected when(at: string | null): string {
    return at ? instant(at) : '—';
  }
}
