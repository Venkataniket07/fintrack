import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { Run } from '../../models/rules';
import { RulesService } from '../../rules.service';
import { Snackbar } from '../../shared/snackbar';
import { buttonIn, flat } from '../../testing/dialog-helpers';
import { full, info, ruleset, run, status } from '../../testing/rules-fixture';
import { RulesHistory } from './history';

describe('Rules history page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<RulesHistory>;
  let svc: RulesService;

  const VERSIONS = [info(3, 'active'), info(2, 'retired', { source: 'seed' }), info(1, 'retired')];

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [RulesHistory],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    svc = TestBed.inject(RulesService);
    svc.active.set(full(info(3, 'active'), ruleset()));
    svc.status.set(status({ rulesets: VERSIONS }));
    fixture = TestBed.createComponent(RulesHistory);
    fixture.detectChanges();
    // ngOnInit reads the rules again.
    http.expectOne('/api/rules').flush(status({ rulesets: VERSIONS }));
    http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset()));
  });

  afterEach(() => {
    http.verify();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => flat(root());
  const cells = (selector: string) =>
    [...root().querySelector(selector)!.querySelectorAll('td')].map((c) => flat(c));
  const runRows = () => [...root().querySelectorAll('tr.run')];
  const click = (scope: ParentNode, label: string) => {
    buttonIn(scope, label)!.click();
    fixture.detectChanges();
  };

  function show(runs: Run[]) {
    http.expectOne('/api/rules/runs').flush({ items: runs });
    fixture.detectChanges();
  }

  const apply = (id: number, over: Partial<Run> = {}) =>
    run(id, {
      kind: 'apply',
      ruleset_id: 3,
      from_ruleset_id: 2,
      rows_changed: 96,
      skipped_manual: 7,
      ...over,
    });

  it('lists what was applied and undone, newest first, and leaves previews out', () => {
    show([
      apply(5),
      run(4),
      run(3, {
        kind: 'undo',
        ruleset_id: 2,
        state: 'partially_undone',
        stale: 2,
        rows_changed: 31,
        skipped_manual: 2,
      }),
    ]);
    expect(
      runRows().map((r) =>
        [...r.querySelectorAll('td')]
          .slice(0, 3)
          .map((c) => flat(c))
          .join('|'),
      ),
    ).toEqual(['Apply|3|24 Nov 2026', 'Undo of an apply|2|24 Nov 2026']);
    expect(flat(runRows()[0])).toContain('Done');
    expect(flat(runRows()[1])).toContain('Partly undone');
    expect(flat(runRows()[1])).toContain('2 not put back');
  });

  it('says nothing has been applied when there is nothing', () => {
    show([run(4)]);
    expect(text()).toContain('Nothing has been applied yet.');
  });

  it('opens the changes of a run and pages through them', () => {
    show([apply(5)]);
    click(runRows()[0], 'Changes');
    http.expectOne('/api/rules/runs/5/changes?after=0').flush({
      items: [
        {
          txn_id: 7,
          before_key: 'food',
          before_source: 'rule',
          after_key: null,
          after_source: 'none',
          rule_id: null,
          rule: null,
          via: 'none',
        },
      ],
      next_after: 7,
    });
    fixture.detectChanges();
    expect(cells('.drawer tbody tr')).toEqual(['7', 'Food', 'No category', 'no rule']);
    click(root(), 'Show more');
    http.expectOne('/api/rules/runs/5/changes?after=7').flush({ items: [], next_after: null });
    click(runRows()[0], 'Changes');
    expect(root().querySelector('.drawer')).toBeNull();
  });

  it('lists the rows an undo left alone', () => {
    show([run(3, { kind: 'undo', state: 'partially_undone', stale: 2, ruleset_id: 3 })]);
    click(runRows()[0], '2 not put back');
    http.expectOne('/api/rules/runs/3/conflicts').flush({ items: [1188, 1190] });
    fixture.detectChanges();
    expect(flat(root().querySelector('.drawer'))).toContain('Rows: 1188, 1190');
  });

  describe('with applying switched on', () => {
    beforeEach(() => {
      svc.status.set(status({ rulesets: VERSIONS }));
      fixture.detectChanges();
    });

    it('asks before undoing, and puts the previous version back in use unless that is unticked', () => {
      show([apply(5)]);
      click(runRows()[0], 'Undo');
      expect(text()).toContain('Undo this apply?');
      click(root(), 'Keep it');
      expect(text()).not.toContain('Undo this apply?');
      click(runRows()[0], 'Undo');
      (root().querySelector('.ask input[type="checkbox"]') as HTMLInputElement).click();
      click(root(), 'Yes, undo it');
      const post = http.expectOne({ method: 'POST', url: '/api/rules/runs/5/undo' });
      expect(post.request.body).toEqual({ reactivate: false });
      post.flush({
        run: run(6, { kind: 'undo' }),
        applied: 96,
        skipped_manual: 0,
        stale: 2,
        new_rows: 0,
      });
      http.expectOne('/api/rules').flush(status({ rulesets: VERSIONS }));
      http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset()));
      http.expectOne('/api/rules/runs').flush({ items: [apply(5, { state: 'partially_undone' })] });
      expect(TestBed.inject(Snackbar).current()?.text).toBe('Undone. 2 left as you set them.');
    });

    it('offers a row-only undo for a rerun of the active version', () => {
      show([apply(5, { from_ruleset_id: 3 })]);
      click(runRows()[0], 'Undo');
      expect(buttonIn(root(), 'Yes, undo it')).toBeTruthy();
      expect(root().querySelector('.ask input[type="checkbox"]')).toBeNull();
    });

    it('offers to continue or undo an apply that stopped part way, and continues it', () => {
      show([apply(5, { state: 'failed', error: 'OperationalError', rows_changed: 87 })]);
      const banner = root().querySelector<HTMLElement>('[data-testid="stopped"]')!;
      expect(flat(banner)).toContain('The apply of version 3 stopped part way.');
      expect(buttonIn(banner, 'Undo what it did')).toBeDefined();
      click(banner, 'Continue');
      http
        .expectOne({ method: 'POST', url: '/api/rules/runs/5/resume' })
        .flush({ run: apply(5), applied: 55, skipped_manual: 4, stale: 0, new_rows: 0 });
      http.expectOne('/api/rules').flush(status({ rulesets: VERSIONS }));
      http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset()));
      http.expectOne('/api/rules/runs').flush({ items: [apply(5)] });
      fixture.detectChanges();
      expect(root().querySelector('[data-testid="stopped"]')).toBeNull();
    });

    it('says why a continue was refused', () => {
      show([apply(5, { state: 'failed' })]);
      click(root(), 'Continue');
      http
        .expectOne('/api/rules/runs/5/resume')
        .flush(
          { detail: { code: 'run_busy', message: 'Run 6 is running.' } },
          { status: 409, statusText: 'x' },
        );
      http.expectOne('/api/rules/runs').flush({ items: [apply(5, { state: 'failed' })] });
      fixture.detectChanges();
      expect(flat(root().querySelector('.error'))).toContain('Run 6 is running.');
    });
  });

  it('lists the earlier versions with who made them and when they were used', () => {
    show([]);
    const rows = [...root().querySelectorAll('tr.version')].map((r) => flat(r));
    expect(rows[0]).toContain('3');
    expect(rows[0]).toContain('In use');
    expect(rows[1]).toContain('Imported from categories.yaml');
    expect(rows[2]).toContain('You');
    expect(rows[2]).toContain('to 13 Nov 2026');
  });

  it('copies an earlier version into the draft and goes to it', () => {
    const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    show([]);
    click(root().querySelectorAll<HTMLElement>('tr.version')[1], 'Copy to the draft');
    const post = http.expectOne({ method: 'POST', url: '/api/rules/drafts' });
    expect(post.request.body).toEqual({ from_id: 2 });
    post.flush(info(4, 'draft'), { status: 201, statusText: 'Created' });
    http.expectOne('/api/rules').flush(status({ rulesets: VERSIONS }));
    http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset()));
    expect(go).toHaveBeenCalledWith(['/rules'], { queryParams: { view: 'draft' } });
  });

  it('turns Copy off while a draft is open and says why', () => {
    svc.draft.set(full(info(4, 'draft'), ruleset()));
    show([]);
    for (const row of root().querySelectorAll<HTMLElement>('tr.version')) {
      const b = buttonIn(row, 'Copy to the draft');
      if (b) expect(b.disabled).toBe(true);
    }
    expect(root().querySelector('[data-testid="draft-open"]')!.textContent).toContain(
      'only one draft is open at a time',
    );
  });

  it('says why a copy was refused', () => {
    show([]);
    click(root().querySelectorAll<HTMLElement>('tr.version')[1], 'Copy to the draft');
    http.expectOne('/api/rules/drafts').flush(
      {
        detail: {
          code: 'draft_exists',
          message: 'Version 4 is already a draft; edit it or discard it first.',
        },
      },
      { status: 409, statusText: 'x' },
    );
    fixture.detectChanges();
    expect(flat(root().querySelector('.error'))).toContain('Version 4 is already a draft');
  });

  it('offers a retry when the history does not load', () => {
    http.expectOne('/api/rules/runs').flush('x', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    expect(text()).toContain('Could not load the history.');
    click(root(), 'Retry');
    http.expectOne('/api/rules/runs');
  });

  describe('a run that a job is walking', () => {
    const walking = (over: Partial<Run> = {}) =>
      apply(5, { state: 'running', rows_seen: 40, rows_changed: 9, ...over });

    beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }));
    afterEach(() => {
      fixture.destroy();
      vi.useRealTimers();
    });

    it('is picked up when the page is opened, with Continue and Undo off until it ends', () => {
      show([walking(), apply(4, { state: 'failed' })]);
      http.expectOne('/api/rules/runs/5').flush(walking());
      fixture.detectChanges();
      expect(flat(root().querySelector('[data-testid="following"]'))).toContain(
        '40 transactions checked',
      );
      expect(root().querySelector('[data-testid="stopped"]')).toBeNull();
      for (const b of root().querySelectorAll<HTMLButtonElement>('tr.run button')) {
        if (b.textContent?.trim() === 'Undo') expect(b.disabled).toBe(true);
      }
    });

    it('is followed after Continue, and the page says so and reads again when it ends', () => {
      show([apply(5, { state: 'failed', rows_changed: 87 })]);
      click(root().querySelector<HTMLElement>('[data-testid="stopped"]')!, 'Continue');
      http
        .expectOne({ method: 'POST', url: '/api/rules/runs/5/resume' })
        .flush({ run: walking(), applied: 0, skipped_manual: 0, stale: 0, new_rows: 0 });
      http.expectOne('/api/rules').flush(status({ rulesets: VERSIONS }));
      http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset()));
      http.expectOne('/api/rules/runs').flush({ items: [walking()] });
      fixture.detectChanges();
      http.expectOne('/api/rules/runs/5').flush(walking());
      fixture.detectChanges();
      expect(root().querySelector('[data-testid="following"]')).not.toBeNull();
      vi.advanceTimersByTime(1000);
      http.expectOne('/api/rules/runs/5').flush(apply(5, { state: 'completed' }));
      http.expectOne('/api/rules').flush(status({ rulesets: VERSIONS }));
      http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset()));
      http.expectOne('/api/rules/runs').flush({ items: [apply(5)] });
      fixture.detectChanges();
      expect(root().querySelector('[data-testid="following"]')).toBeNull();
      expect(TestBed.inject(Snackbar).current()?.text).toBe('Finished.');
    });

    it('says when it stopped before it finished', () => {
      show([walking()]);
      http.expectOne('/api/rules/runs/5').flush(walking());
      vi.advanceTimersByTime(1000);
      http
        .expectOne('/api/rules/runs/5')
        .flush(apply(5, { state: 'failed', error: 'OperationalError' }));
      http.expectOne('/api/rules').flush(status({ rulesets: VERSIONS }));
      http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset()));
      http.expectOne('/api/rules/runs').flush({ items: [apply(5, { state: 'failed' })] });
      fixture.detectChanges();
      expect(TestBed.inject(Snackbar).current()?.text).toBe(
        'It stopped before it finished. You can continue it below.',
      );
      expect(root().querySelector('[data-testid="stopped"]')).not.toBeNull();
    });
  });
});
