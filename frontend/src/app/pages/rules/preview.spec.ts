import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, provideRouter } from '@angular/router';
import { Dialog } from '@angular/cdk/dialog';
import { vi } from 'vitest';
import { Run } from '../../models/rules';
import { RulesService } from '../../rules.service';
import { buttonIn, flat, tick } from '../../testing/dialog-helpers';
import { full, info, ruleset, run, status } from '../../testing/rules-fixture';
import { RulesPreview } from './preview';

describe('Rules preview page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<RulesPreview>;
  let svc: RulesService;

  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    await TestBed.configureTestingModule({
      imports: [RulesPreview],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        {
          provide: ActivatedRoute,
          useValue: { snapshot: { paramMap: convertToParamMap({ runId: '9' }) } },
        },
      ],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    svc = TestBed.inject(RulesService);
    svc.active.set(full(info(3, 'active'), ruleset()));
    svc.draft.set(full(info(4, 'draft'), ruleset()));
    svc.status.set(status());
    svc.state.set('ready');
    fixture = TestBed.createComponent(RulesPreview);
    fixture.detectChanges();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    fixture.destroy();
    http.verify();
    vi.useRealTimers();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => flat(root());
  const shows = (r: Run) => {
    http.expectOne('/api/rules/runs/9').flush(r);
    fixture.detectChanges();
  };
  const click = (label: string) => {
    buttonIn(root(), label)!.click();
    fixture.detectChanges();
  };
  const confirmation = () => document.body.querySelector<HTMLElement>('app-apply-confirm')!;
  const answer = (label: string) => {
    buttonIn(confirmation(), label)!.click();
    tick();
    fixture.detectChanges();
  };
  const apply = () => {
    click('Apply to my transactions');
    tick();
    answer('Apply to my transactions');
  };
  const kpi = (id: string) => flat(root().querySelector(`[data-testid="${id}"]`));

  it('shows the active version as the one being reapplied', () => {
    shows(run(9, { ruleset_id: 3, from_ruleset_id: 3 }));
    expect(text()).toContain('The rules in use would change 12 transactions');
    expect(text()).toContain('Apply the rules in use to your stored transactions.');
    expect(root().querySelector('header a')?.getAttribute('href')).toBe('/rules');
    expect(buttonIn(root(), 'Apply to my transactions')?.disabled).toBe(false);
  });

  it('shows how many would change, how many are left alone and how many have a category the rules lack', () => {
    shows(
      run(9, {
        rows_changed: 142,
        skipped_manual: 9,
        summary: {
          moves: [
            ['none', 'food', 100],
            ['food', 'groceries', 42],
          ],
          unknown_key_rows: 3,
        },
      }),
    );
    expect(text()).toContain('The draft would change 142 transactions');
    expect([kpi('changed'), kpi('manual'), kpi('unknown')]).toEqual(['142', '9', '3']);
    expect(text()).toContain("3 transactions have a category the draft doesn't have.");
  });

  it('lists the biggest moves with category names, and "No category" for a row without one', () => {
    shows(
      run(9, {
        summary: {
          moves: [
            ['none', 'food', 100],
            ['food', 'groceries', 42],
          ],
          unknown_key_rows: 0,
        },
      }),
    );
    const rows = [...root().querySelectorAll('section[aria-label="Biggest moves"] tbody tr')].map(
      (r) => [...r.querySelectorAll('td')].map((c) => flat(c).replace('→ ', '')),
    );
    expect(rows).toEqual([
      ['No category', 'Food', '100'],
      ['Food', 'Groceries', '42'],
    ]);
  });

  it('adds what the biggest moves leave out, so they sum to the count', () => {
    shows(
      run(9, { rows_changed: 44, summary: { moves: [['none', 'food', 41]], unknown_key_rows: 0 } }),
    );
    const rest = root().querySelector('[data-testid="rest"]')!;
    expect(flat(rest)).toContain('And more moves');
    expect(flat(rest.lastElementChild!)).toBe('3');
  });

  it('says the transactions set by hand are not touched', () => {
    shows(run(9, { skipped_manual: 36 }));
    expect(flat(root().querySelector('[data-testid="protected"]'))).toContain(
      '36 transactions you categorised yourself are not touched.',
    );
  });

  it('asks before applying, and sends nothing on Cancel', () => {
    shows(run(9, { rows_changed: 44, skipped_manual: 36 }));
    click('Apply to my transactions');
    tick();
    const asked = flat(confirmation());
    expect(asked).toContain('Apply the draft?');
    expect(asked).toContain(
      '44 transactions move onto version 4, which becomes the version in use.',
    );
    expect(asked).toContain('36 you set yourself stay as they are.');
    expect(asked).toContain('The last 20 applies can be undone.');
    http.expectNone('/api/rules/apply');
    answer('Cancel');
    http.expectNone('/api/rules/apply');
    expect(buttonIn(root(), 'Apply to my transactions')!.disabled).toBe(false);
  });

  it('says so when nothing would change', () => {
    shows(run(9, { rows_changed: 0, summary: { moves: [], unknown_key_rows: 0 } }));
    expect(text()).toContain('No transaction would change.');
    expect(buttonIn(root(), 'See every change')).toBeUndefined();
  });

  it('shows counts only for a preview too big to list', () => {
    shows(run(9, { aggregate_only: true, rows_changed: 90000 }));
    expect(root().querySelector('[data-testid="aggregate"]')).not.toBeNull();
    expect(buttonIn(root(), 'See every change')).toBeUndefined();
  });

  it('lists the changes a page at a time, by row', () => {
    shows(run(9));
    click('See every change');
    http.expectOne('/api/rules/runs/9/changes?after=0').flush({
      items: [
        {
          txn_id: 5,
          before_key: null,
          before_source: 'none',
          after_key: 'food',
          after_source: 'rule',
          rule_id: 1,
          rule: 'swiggy',
          via: 'rule',
        },
      ],
      next_after: 5,
    });
    fixture.detectChanges();
    expect(
      [...root().querySelector('.drawer tbody tr')!.querySelectorAll('td')].map((c) => flat(c)),
    ).toEqual(['5', 'No category', 'Food', 'swiggy']);
    click('Show more');
    http.expectOne('/api/rules/runs/9/changes?after=5').flush({
      items: [
        {
          txn_id: 8,
          before_key: 'food',
          before_source: 'rule',
          after_key: 'groceries',
          after_source: 'rule',
          rule_id: 2,
          rule: 'food',
          via: 'refund',
        },
      ],
      next_after: null,
    });
    fixture.detectChanges();
    expect(root().querySelectorAll('.drawer tbody tr')).toHaveLength(2);
    expect(flat(root().querySelectorAll('.drawer tbody tr')[1].lastElementChild!)).toBe(
      'the refund rule, from food',
    );
    expect(buttonIn(root(), 'Show more')).toBeUndefined();
  });

  it('applies the preview and says what happened', () => {
    svc.status.set(status());
    shows(run(9, { rows_changed: 12 }));
    apply();
    const post = http.expectOne({ method: 'POST', url: '/api/rules/apply' });
    expect(post.request.body).toEqual({ dry_run_id: 9 });
    post.flush({
      run: run(10, { kind: 'apply' }),
      applied: 12,
      skipped_manual: 3,
      stale: 0,
      new_rows: 4,
    });
    http.expectOne('/api/rules').flush(status());
    http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset()));
    fixture.detectChanges();
    const done = flat(root().querySelector('[data-testid="applied"]'));
    expect(done).toContain('Applied: 12 changed.');
    expect(done).toContain('3 you set yourself were left alone.');
    expect(done).toContain('4 new transactions came in meanwhile and were left as they are.');
    tick();
    expect(document.activeElement).toBe(root().querySelector('[data-testid="applied"]'));
  });

  describe('when a job walks the apply', () => {
    const start = () => {
      shows(run(9, { rows_changed: 12 }));
      apply();
      http.expectOne('/api/rules/apply').flush({
        run: run(10, {
          kind: 'apply',
          state: 'running',
          dry_run_id: 9,
          rows_seen: 0,
          rows_changed: 0,
        }),
        applied: 0,
        skipped_manual: 0,
        stale: 0,
        new_rows: 0,
      });
      http.expectOne('/api/rules').flush(status());
      http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset()));
      fixture.detectChanges(); // the progress is there now and reads the run
      http.expectOne('/api/rules/runs/10').flush(
        run(10, {
          kind: 'apply',
          state: 'running',
          dry_run_id: 9,
          rows_seen: 80,
          rows_changed: 5,
        }),
      );
      http.expectOne('/api/rules/runs/9').flush(run(9, { rows_seen: 200 }));
      fixture.detectChanges();
    };

    it('shows its progress instead of saying it is applied, and says what happened when it is done', () => {
      start();
      expect(root().querySelector('[data-testid="applied"]')).toBeNull();
      expect(flat(root().querySelector('[data-testid="progress"]'))).toContain(
        '80 of 200 transactions checked',
      );
      const poll = (state: 'running' | 'completed') =>
        run(10, {
          kind: 'apply',
          state,
          dry_run_id: 9,
          rows_seen: 200,
          rows_changed: 12,
          skipped_manual: 3,
          stale: 1,
          summary: { new_rows: 4 },
        });
      vi.advanceTimersByTime(1000);
      http.expectOne('/api/rules/runs/10').flush(poll('completed'));
      fixture.detectChanges();
      const done = flat(root().querySelector('[data-testid="applied"]'));
      expect(done).toContain('Applied: 12 changed.');
      expect(done).toContain('3 you set yourself were left alone. 1 changed since the preview.');
      expect(done).toContain('4 new transactions came in meanwhile');
      expect(root().querySelector('[data-testid="progress"]')).toBeNull();
    });

    it('sends the person to History when the apply stopped before it finished, and offers no second apply', () => {
      start();
      vi.advanceTimersByTime(1000);
      http.expectOne('/api/rules/runs/10').flush(
        run(10, {
          kind: 'apply',
          state: 'failed',
          dry_run_id: 9,
          rows_seen: 80,
          error: 'OperationalError',
        }),
      );
      fixture.detectChanges();
      const box = flat(root().querySelector('[data-testid="stopped"]'));
      expect(box).toContain('The apply stopped before it finished.');
      expect(root().querySelector('[data-testid="stopped"] a')!.getAttribute('href')).toBe(
        '/rules/history',
      );
      expect(buttonIn(root(), 'Apply to my transactions')).toBeUndefined();
    });
  });

  it('says when the preview is out of date and sends the person back to the draft', () => {
    svc.status.set(status());
    shows(run(9));
    apply();
    http
      .expectOne('/api/rules/apply')
      .flush(
        { detail: { code: 'preview_expired', message: 'This preview has expired.' } },
        { status: 410, statusText: 'Gone' },
      );
    fixture.detectChanges();
    const error = flat(root().querySelector('.error'));
    expect(error).toContain('This preview has expired.');
    expect(error).toContain('Back to the draft and preview it again.');
    expect(root().querySelector('.error a')!.getAttribute('href')).toBe('/rules?view=draft');
    expect(buttonIn(root(), 'Apply to my transactions')!.disabled).toBe(false);
  });

  it('says a preview that is no longer kept is gone', () => {
    http
      .expectOne('/api/rules/runs/9')
      .flush(
        { detail: { code: 'not_found', message: 'no run 9' } },
        { status: 404, statusText: 'x' },
      );
    fixture.detectChanges();
    expect(text()).toContain('This preview is no longer kept.');
  });

  it('does not treat an apply as a preview', () => {
    shows(run(9, { kind: 'apply' }));
    expect(text()).toContain('This preview is no longer kept.');
  });

  it('offers a retry when the preview does not load', () => {
    http.expectOne('/api/rules/runs/9').flush('x', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    expect(text()).toContain('Could not load the preview.');
    click('Retry');
    http.expectOne('/api/rules/runs/9');
  });
});
