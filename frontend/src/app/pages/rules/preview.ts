import { Dialog } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { refusalOr } from '../../api-error';
import { Change, Outcome, Run } from '../../models/rules';
import { RulesService, ruleCode } from '../../rules.service';
import { Badge } from '../../shared/badge';
import { Callout } from '../../shared/callout';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { focusNext } from '../../shared/focus';
import { LoadFailure } from '../../shared/load-failure';
import { ApplyConfirm, ApplyConfirmData } from './apply-confirm';
import { decidedBy } from './change-label';
import { RunProgress } from './run-progress';

type Load = 'loading' | 'ready' | 'gone' | 'error';

// The codes after which the preview cannot be applied and the draft has to be previewed again.
const OUT_OF_DATE = ['preview_stale', 'preview_expired', 'ruleset_changed'];

// A preview of how a ruleset would categorize stored transactions.
@Component({
  selector: 'app-rules-preview',
  imports: [RouterLink, Badge, Callout, LoadFailure, RunProgress],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './preview.scss',
  templateUrl: './preview.html',
})
export class RulesPreview implements OnInit {
  protected readonly svc = inject(RulesService);
  private readonly dialog = inject(Dialog);
  private readonly host: HTMLElement = inject(ElementRef).nativeElement;
  private readonly injector = inject(Injector);
  private readonly id = Number(inject(ActivatedRoute).snapshot.paramMap.get('runId'));

  protected readonly load = signal<Load>('loading');
  protected readonly run = signal<Run | null>(null);
  protected readonly listing = signal(false);
  protected readonly changes = signal<Change[]>([]);
  protected readonly next = signal<number | null>(null);
  protected readonly listFailed = signal(false);
  protected readonly applying = signal(false);
  protected readonly outcome = signal<Outcome | null>(null);
  protected readonly following = signal<number | null>(null); // the apply, while a job is still walking it
  protected readonly stopped = signal(false);
  protected readonly refusal = signal<{ message: string; outOfDate: boolean } | null>(null);
  protected readonly decidedBy = decidedBy;

  protected readonly activePreview = computed(() => {
    const r = this.run();
    return r !== null && r.ruleset_id === r.from_ruleset_id;
  });
  protected readonly backLabel = computed(() =>
    this.activePreview() ? 'Back to Rules' : 'Back to the draft',
  );
  protected readonly backParams = computed(() => (this.activePreview() ? {} : { view: 'draft' }));
  protected readonly moves = computed(() => this.run()?.summary?.moves ?? []);
  protected readonly unknownKeyRows = computed(() => this.run()?.summary?.unknown_key_rows ?? 0);

  // The list of moves stops at the most common; this is what it leaves out.
  protected readonly remainder = computed(() => {
    const changed = this.run()?.rows_changed ?? 0;
    return this.moves().reduce((left, m) => left - m[2], changed);
  });

  ngOnInit() {
    if (this.svc.state() !== 'ready') this.svc.load();
    this.fetch();
  }

  protected fetch() {
    this.load.set('loading');
    this.svc.run(this.id).subscribe({
      next: (r) => {
        this.run.set(r);
        this.load.set(r.kind === 'dry_run' ? 'ready' : 'gone');
      },
      error: (e: unknown) => this.load.set(ruleCode(e) === 'not_found' ? 'gone' : 'error'),
    });
  }

  protected label(key: string): string {
    if (key === 'none') return 'No category';
    const active = this.svc.active();
    const version = this.activePreview() ? active : (this.svc.draft() ?? active);
    const cats = version?.ruleset.categories ?? [];
    return cats.find((c) => c.key === key)?.label ?? key;
  }

  protected toggleList() {
    if (this.listing()) {
      this.listing.set(false);
      return;
    }
    this.listing.set(true);
    if (this.changes().length === 0) this.more();
  }

  // The next page of the change list, by row id.
  protected more() {
    this.listFailed.set(false);
    this.svc.changesOf(this.id, this.next() ?? 0).subscribe({
      next: (page) => {
        this.changes.update((c) => [...c, ...page.items]);
        this.next.set(page.next_after);
      },
      error: () => this.listFailed.set(true),
    });
  }

  // The job that was walking the apply has ended: the outcome is what the run itself says.
  protected ended(r: Run) {
    this.focusResult();
    this.following.set(null);
    if (r.state === 'completed') {
      this.outcome.set({
        run: r,
        applied: r.rows_changed,
        skipped_manual: r.skipped_manual,
        stale: r.stale,
        new_rows: r.summary?.new_rows ?? 0,
      });
    } else {
      this.stopped.set(true);
    }
  }

  protected confirm(opener: HTMLElement) {
    const r = this.run();
    if (!r || this.applying()) return;
    const data: ApplyConfirmData = {
      changed: r.rows_changed,
      skipped: r.skipped_manual,
      version: this.activePreview() ? null : (this.svc.draft()?.info.version ?? null),
    };
    this.dialog
      .open<boolean>(ApplyConfirm, { ...FRAME_CONFIG, data, restoreFocus: opener })
      .closed.subscribe((yes) => {
        if (yes) this.apply(r);
      });
  }

  // The Apply button is off or gone by now.
  private focusResult() {
    focusNext(this.host, this.injector, '[data-result]');
  }

  private apply(r: Run) {
    if (this.applying()) return;
    this.applying.set(true);
    this.refusal.set(null);
    this.svc.apply(r.id).subscribe({
      next: (o) => {
        this.applying.set(false);
        if (o.run.state === 'running') this.following.set(o.run.id);
        else this.outcome.set(o);
        this.focusResult();
      },
      error: (e: unknown) => {
        this.applying.set(false);
        const code = ruleCode(e);
        this.refusal.set({
          message: refusalOr(e, 'The apply did not finish. See History to continue or undo it.'),
          outOfDate: code !== null && OUT_OF_DATE.includes(code),
        });
        this.focusResult();
      },
    });
  }
}
