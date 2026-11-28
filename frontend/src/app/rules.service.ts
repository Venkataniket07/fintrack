import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, Subscription, forkJoin, map, of, switchMap, tap } from 'rxjs';
import { LoadState } from './load-state';
import {
  Changes,
  Outcome,
  Preview,
  Rule,
  RuleCategory,
  Run,
  RulesStatus,
  Ruleset,
  RulesetFull,
  RulesetInfo,
} from './models/rules';
import { diff, withCategory, withRule, withoutRule } from './pages/rules/ruleset-edit';

// The API's refusal code for a failed call (`draft_exists`, `stale_ruleset`, `invalid_ruleset`, ...), or null.
export function ruleCode(e: unknown): string | null {
  if (!(e instanceof HttpErrorResponse)) return null;
  const code = (e.error as { detail?: { code?: unknown } } | null)?.detail?.code;
  return typeof code === 'string' ? code : null;
}

// The rules in use and the one draft beside them. Rules in use are never edited: a change is saved into the draft (made
// from the rules in use when none is open), and nothing counts until the draft is previewed and applied.
@Injectable({ providedIn: 'root' })
export class RulesService {
  private readonly http = inject(HttpClient);

  readonly status = signal<RulesStatus | null>(null);
  readonly active = signal<RulesetFull | null>(null);
  readonly draft = signal<RulesetFull | null>(null);
  readonly state = signal<LoadState>('loading');
  private inflight: Subscription | null = null;

  readonly changes = computed(() => {
    const a = this.active();
    const d = this.draft();
    return a && d ? diff(a.ruleset, d.ruleset) : null;
  });

  // `quiet` keeps what is on screen while it loads. A newer call cancels an older one still in flight.
  load(quiet = false) {
    this.inflight?.unsubscribe();
    if (!quiet) this.state.set('loading');
    this.inflight = this.http
      .get<RulesStatus>('/api/rules')
      .pipe(
        switchMap((status) => {
          const draft = status.rulesets.find((r) => r.state === 'draft') ?? null;
          return forkJoin({
            status: of(status),
            active: status.active
              ? this.http.get<RulesetFull>(`/api/rules/${status.active.id}`)
              : of(null),
            draft: draft ? this.http.get<RulesetFull>(`/api/rules/${draft.id}`) : of(null),
          });
        }),
      )
      .subscribe({
        next: (all) => {
          this.status.set(all.status);
          this.active.set(all.active);
          this.draft.set(all.draft);
          this.state.set('ready');
        },
        error: () => {
          if (!quiet) this.state.set('error');
        },
      });
  }

  private refreshStatus() {
    this.http
      .get<RulesStatus>('/api/rules')
      .subscribe({ next: (s) => this.status.set(s), error: () => undefined });
  }

  // The draft that is open, or a new one copied from the rules in use (or from `fromId`).
  private openDraft(): Observable<RulesetFull> {
    const open = this.draft();
    if (open) return of(open);
    return this.http
      .post<RulesetInfo>('/api/rules/drafts', {})
      .pipe(switchMap((info) => this.http.get<RulesetFull>(`/api/rules/${info.id}`)));
  }

  // Replace the draft's rules and categories with what `change` makes of them. A refusal (stale_ruleset, invalid_ruleset)
  // is the caller's to show; the draft on screen stays as it was.
  private edit(change: (rs: Ruleset) => Ruleset): Observable<RulesetFull> {
    return this.openDraft().pipe(
      switchMap((d) => {
        const ruleset = change(d.ruleset);
        return this.http
          .put<RulesetInfo>(`/api/rules/${d.info.id}`, {
            ruleset,
            expected_revision: d.info.revision,
          })
          .pipe(map((info): RulesetFull => ({ info, ruleset })));
      }),
      tap((full) => {
        this.draft.set(full);
        this.refreshStatus();
      }),
    );
  }

  // `replaces` is the name of the rule being edited, which may have been renamed in the form.
  saveRule(rule: Rule, replaces: string | null = null) {
    return this.edit((rs) => withRule(rs, rule, replaces));
  }

  removeRule(ref: string) {
    return this.edit((rs) => withoutRule(rs, ref));
  }

  addCategory(category: RuleCategory) {
    return this.edit((rs) => withCategory(rs, category));
  }

  // Take one rule back to what the rules in use say: its old self, or gone when they have none of that name.
  putBack(ref: string) {
    const before = this.active()?.ruleset.rules.find((r) => r.ref === ref);
    return this.edit((rs) => (before ? withRule(rs, before, ref) : withoutRule(rs, ref)));
  }

  discardDraft(): Observable<void> {
    const d = this.draft();
    if (!d) return of(undefined);
    return this.http.delete<void>(`/api/rules/${d.info.id}`).pipe(
      tap(() => {
        this.draft.set(null);
        this.refreshStatus();
      }),
    );
  }

  // Copy an earlier version into the draft, to go back to it. Refused with `draft_exists` while a draft is open.
  draftFrom(id: number): Observable<RulesetInfo> {
    return this.http
      .post<RulesetInfo>('/api/rules/drafts', { from_id: id })
      .pipe(tap(() => this.load(true)));
  }

  // Preview how the selected version would categorize stored transactions.
  preview(scope: 'draft' | 'active' = 'draft'): Observable<Preview> {
    const target = scope === 'active' ? this.active() : this.draft();
    return this.http.post<Preview>(
      `/api/rules/${target?.info.id ?? 0}/dry-run`,
      null,
      scope === 'active' ? { params: { scope } } : {},
    );
  }

  apply(dryRunId: number): Observable<Outcome> {
    return this.http
      .post<Outcome>('/api/rules/apply', { dry_run_id: dryRunId })
      .pipe(tap(() => this.load(true)));
  }

  run(id: number): Observable<Run> {
    return this.http.get<Run>(`/api/rules/runs/${id}`);
  }

  cancel(runId: number): Observable<Run> {
    return this.http.post<Run>(`/api/rules/runs/${runId}/cancel`, null);
  }

  runs(): Observable<Run[]> {
    return this.http.get<{ items: Run[] }>('/api/rules/runs').pipe(map((r) => r.items));
  }

  changesOf(runId: number, after = 0): Observable<Changes> {
    return this.http.get<Changes>(`/api/rules/runs/${runId}/changes`, { params: { after } });
  }

  conflicts(runId: number): Observable<number[]> {
    return this.http
      .get<{ items: number[] }>(`/api/rules/runs/${runId}/conflicts`)
      .pipe(map((r) => r.items));
  }

  undo(runId: number, reactivate = true): Observable<Outcome> {
    return this.http
      .post<Outcome>(`/api/rules/runs/${runId}/undo`, { reactivate })
      .pipe(tap(() => this.load(true)));
  }

  resume(runId: number): Observable<Outcome> {
    return this.http
      .post<Outcome>(`/api/rules/runs/${runId}/resume`, null)
      .pipe(tap(() => this.load(true)));
  }
}
