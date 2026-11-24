import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { RulesService, ruleCode } from './rules.service';
import { category, full, info, rule, ruleset, run, status } from './testing/rules-fixture';

describe('RulesService', () => {
  let http: HttpTestingController;
  let svc: RulesService;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    svc = TestBed.inject(RulesService);
  });

  afterEach(() => http.verify());

  // The status first, then the content of the rules in use and of the draft when there is one.
  function load(draft = false) {
    svc.load();
    const st = draft ? status({ rulesets: [info(4, 'draft'), info(3, 'active')] }) : status();
    http.expectOne('/api/rules').flush(st);
    http.expectOne('/api/rules/3').flush(full(info(3, 'active')));
    if (draft)
      http
        .expectOne('/api/rules/4')
        .flush(full(info(4, 'draft'), ruleset({ rules: [rule('swiggy', 10)] })));
  }

  it('loads the rules in use and no draft', () => {
    load();
    expect(svc.state()).toBe('ready');
    expect(svc.active()?.info.id).toBe(3);
    expect(svc.draft()).toBeNull();
    expect(svc.changes()).toBeNull();
  });

  it('loads the open draft and what it changes', () => {
    load(true);
    expect(svc.draft()?.info.id).toBe(4);
    expect(svc.changes()?.removed.map((r) => r.ref)).toEqual(['bigbasket']);
  });

  it('says it failed when the status does not load', () => {
    svc.load();
    http.expectOne('/api/rules').flush('x', { status: 500, statusText: 'Server Error' });
    expect(svc.state()).toBe('error');
  });

  it('keeps what is on screen when a quiet load fails', () => {
    load();
    svc.load(true);
    http.expectOne('/api/rules').flush('x', { status: 500, statusText: 'Server Error' });
    expect(svc.state()).toBe('ready');
    expect(svc.active()).not.toBeNull();
  });

  it('makes the draft from the rules in use when a rule is first saved, then saves it whole with the revision', () => {
    load();
    let saved = false;
    svc.saveRule(rule('uber', 25, { category: 'transport' })).subscribe(() => (saved = true));
    http
      .expectOne({ method: 'POST', url: '/api/rules/drafts' })
      .flush(info(4, 'draft'), { status: 201, statusText: 'Created' });
    http.expectOne('/api/rules/4').flush(full(info(4, 'draft')));
    const put = http.expectOne({ method: 'PUT', url: '/api/rules/4' });
    expect(put.request.body.expected_revision).toBe(1);
    expect(put.request.body.ruleset.rules.map((r: { ref: string }) => r.ref)).toEqual([
      'swiggy',
      'bigbasket',
      'uber',
    ]);
    put.flush(info(4, 'draft', { revision: 2 }));
    http.expectOne('/api/rules').flush(status({ rulesets: [info(4, 'draft'), info(3, 'active')] }));
    expect(saved).toBe(true);
    expect(svc.draft()?.info.revision).toBe(2);
    expect(svc.draft()?.ruleset.rules).toHaveLength(3);
  });

  it('saves into the open draft without making another, and names the revision it read', () => {
    load(true);
    svc.saveRule(rule('uber', 25), null).subscribe();
    const put = http.expectOne({ method: 'PUT', url: '/api/rules/4' });
    expect(put.request.body.expected_revision).toBe(1);
    put.flush(info(4, 'draft', { revision: 2 }));
    http.expectOne('/api/rules');
  });

  it('leaves the draft on screen as it was when the save is refused', () => {
    load(true);
    let code: string | null = null;
    svc
      .saveRule(rule('uber', 25, { category: 'nope' }))
      .subscribe({ error: (e) => (code = ruleCode(e)) });
    http
      .expectOne('/api/rules/4')
      .flush(
        { detail: { code: 'invalid_ruleset', message: 'rules.1.category: unknown' } },
        { status: 422, statusText: 'x' },
      );
    expect(code).toBe('invalid_ruleset');
    expect(svc.draft()?.info.revision).toBe(1);
    expect(svc.draft()?.ruleset.rules).toHaveLength(1);
  });

  it('puts a rule back to what the rules in use say, or takes it out when they have none of that name', () => {
    load(true);
    svc.putBack('bigbasket').subscribe();
    const put = http.expectOne('/api/rules/4');
    expect(put.request.body.ruleset.rules.map((r: { ref: string }) => r.ref)).toEqual([
      'swiggy',
      'bigbasket',
    ]);
    put.flush(info(4, 'draft', { revision: 2 }));
    http.expectOne('/api/rules');
    svc.putBack('new-one').subscribe();
    const second = http.expectOne('/api/rules/4');
    expect(second.request.body.ruleset.rules).toHaveLength(2); // nothing of that name to remove, nothing to restore
    expect(second.request.body.expected_revision).toBe(2); // the first save's answer is the revision to name now
    second.flush(info(4, 'draft', { revision: 3 }));
    http.expectOne('/api/rules');
  });

  it('adds a category to the draft', () => {
    load(true);
    svc.addCategory(category('dining', 'Dining out')).subscribe();
    const put = http.expectOne('/api/rules/4');
    expect(put.request.body.ruleset.categories.map((c: { key: string }) => c.key)).toContain(
      'dining',
    );
    put.flush(info(4, 'draft', { revision: 2 }));
    http.expectOne('/api/rules');
  });

  it('discards the draft and forgets it', () => {
    load(true);
    svc.discardDraft().subscribe();
    http
      .expectOne({ method: 'DELETE', url: '/api/rules/4' })
      .flush(null, { status: 204, statusText: 'No Content' });
    http.expectOne('/api/rules').flush(status());
    expect(svc.draft()).toBeNull();
  });

  it('previews the draft and applies a preview, then reads the rules again', () => {
    load(true);
    svc.preview().subscribe();
    http
      .expectOne({ method: 'POST', url: '/api/rules/4/dry-run' })
      .flush({
        run: run(9),
        changed: 12,
        skipped_manual: 3,
        aggregate_only: false,
        moves: [],
        unknown_key_rows: 0,
      });
    svc.apply(9).subscribe();
    const apply = http.expectOne({ method: 'POST', url: '/api/rules/apply' });
    expect(apply.request.body).toEqual({ dry_run_id: 9 });
    apply.flush({
      run: run(10, { kind: 'apply' }),
      applied: 12,
      skipped_manual: 3,
      stale: 0,
      new_rows: 0,
    });
    http.expectOne('/api/rules').flush(status());
    http.expectOne('/api/rules/3').flush(full(info(3, 'active')));
  });

  it('reads a code from a refusal and nothing from any other error', () => {
    const refusal = new HttpErrorResponse({
      status: 409,
      error: { detail: { code: 'draft_exists', message: 'x' } },
    });
    expect(ruleCode(refusal)).toBe('draft_exists');
    expect(ruleCode(new HttpErrorResponse({ status: 0 }))).toBeNull();
    expect(ruleCode(new Error('x'))).toBeNull();
  });
});
