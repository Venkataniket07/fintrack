import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { Rule, Ruleset } from '../../models/rules';
import { Snackbar } from '../../shared/snackbar';
import { buttonIn, flat, tick } from '../../testing/dialog-helpers';
import { category, full, info, rule, ruleset, run, status } from '../../testing/rules-fixture';
import { Rules } from './rules';

describe('Rules page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Rules>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Rules],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Rules);
    fixture.detectChanges();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => flat(root());
  const section = (name: string) =>
    root().querySelector<HTMLElement>(`section[aria-label="${name}"]`)!;
  // The chips that pick the view: "In use", and "Draft" with the number of changes waiting in it.
  const chip = (label: string) =>
    [...root().querySelectorAll<HTMLButtonElement>('.chips button.chip')].find((b) =>
      flat(b).startsWith(label),
    )!;
  const cards = (name: string) => [
    ...section(name).querySelectorAll<HTMLElement>('li[app-rule-card]'),
  ];
  const refs = (name: string) => cards(name).map((c) => flat(c.querySelector('.ref')));
  const click = (scope: ParentNode, label: string) => {
    buttonIn(scope, label)!.click();
    fixture.detectChanges();
  };

  const COMMON: Rule[] = Array.from({ length: 7 }, (_, i) => rule(`rule-${i + 1}`, (i + 1) * 10));

  // The status first, then the rules in use and the draft when there is one; the accounts for the words of a test.
  function show(
    opts: {
      draft?: Ruleset;
      active?: Ruleset;
      inSync?: boolean;
      none?: boolean;
      view?: 'in-use' | 'draft';
      applied?: number | null;
      source?: 'seed' | 'user';
    } = {},
  ) {
    http.expectOne('/api/accounts').flush([]);
    const active = opts.active ?? ruleset({ rules: COMMON });
    const infos = opts.draft ? [info(4, 'draft'), info(3, 'active')] : [info(3, 'active')];
    http.expectOne('/api/rules').flush(
      opts.none
        ? status({ active: null, rulesets: [], applied_id: null, in_sync: false })
        : status({
            active: info(3, 'active', { source: opts.source ?? 'user' }),
            rulesets: infos,
            in_sync: opts.inSync ?? true,
            applied_id: opts.applied === undefined ? 3 : opts.applied,
          }),
    );
    if (!opts.none) {
      http.expectOne('/api/rules/3').flush(full(info(3, 'active'), active));
      if (opts.draft) http.expectOne('/api/rules/4').flush(full(info(4, 'draft'), opts.draft));
    }
    fixture.detectChanges();
    if ((opts.view ?? (opts.draft ? 'draft' : 'in-use')) === 'draft') chip('Draft').click();
    fixture.detectChanges();
  }

  it('says the rules in use are live, with their version, counts and rules', () => {
    show();
    expect(text()).not.toContain('not live');
    expect(flat(section('In use').querySelector('h2'))).toBe('In use');
    expect(flat(section('In use').querySelector('.meta'))).toContain(
      'Version 3 · 3 categories · 7 rules',
    );
    expect(flat(section('In use'))).toContain('Live');
  });

  it('shows the first five rules in use and the rest on request', () => {
    show();
    expect(refs('In use')).toEqual(['rule-1', 'rule-2', 'rule-3', 'rule-4', 'rule-5']);
    click(section('In use'), 'Show all');
    expect(refs('In use')).toHaveLength(7);
    click(section('In use'), 'Show fewer');
    expect(refs('In use')).toHaveLength(5);
  });

  it('says in words what a rule looks for', () => {
    show({
      active: ruleset({
        rules: [
          rule('rent', 10, {
            when: {
              op: 'all',
              items: [
                { op: 'equals', field: 'payee', value: 'asha' },
                { op: 'gte', field: 'amount', value: 1800000 },
              ],
            },
          }),
        ],
      }),
    });
    expect(flat(cards('In use')[0].querySelector('.sent'))).toBe(
      'When Payee is exactly asha and Amount is at least ₹18,000.00, give it Food',
    );
  });

  it('shows the rest of a long row of words when asked', () => {
    const items = ['cred', 'billdesk', 'ccpay', 'cardpay', 'ccbill', 'autopay'].map((value) => ({
      op: 'contains_word' as const,
      field: 'narration',
      value,
    }));
    show({ active: ruleset({ rules: [rule('cc', 40, { when: { op: 'any', items } })] }) });
    const card = cards('In use')[0];
    const sent = () => flat(card.querySelector('.sent'));
    const more = buttonIn(card, '+2 more')!;
    expect(more.getAttribute('aria-expanded')).toBe('false');
    expect(card.querySelector<HTMLElement>('.more')!.hidden).toBe(true);
    click(card, '+2 more');
    expect(more.getAttribute('aria-expanded')).toBe('true');
    expect(card.querySelector<HTMLElement>('.more')!.hidden).toBe(false);
    expect(sent()).toContain('cred, billdesk, ccpay, cardpay, ccbill, autopay');
    click(card, 'Show fewer');
    expect(card.querySelector<HTMLElement>('.more')!.hidden).toBe(true);
  });

  it('numbers the rules in the order they are tried, and keeps the name in Details', () => {
    show({
      active: ruleset({
        rules: [rule('later', 20), rule('first', 10, { refund_eligible: true })],
      }),
    });
    expect(refs('In use')).toEqual(['first', 'later']);
    const [first, later] = cards('In use');
    expect(flat(first.querySelector('.ord'))).toBe('10Order');
    expect(flat(first)).toContain('Tried 1st of 2');
    expect(flat(later)).toContain('Tried 2nd of 2');
    expect(flat(first.querySelector('details'))).toContain(
      'Money coming back from this merchant is a refund',
    );
    expect(flat(later.querySelector('details'))).toContain('Not used to recognise refunds');
  });

  it('explains how a transaction gets its category', () => {
    show();
    expect(text()).toContain('How a transaction gets its category');
    expect(text()).toContain('A category you set by hand stays.');
  });

  it('says when the stored transactions are not on the rules in use', () => {
    show({ inSync: false });
    expect(root().querySelector('[data-testid="not-in-sync"]')).not.toBeNull();
  });

  it('does not say the rows are behind when nothing was applied and the rules in use are the imported file', () => {
    show({ inSync: false, applied: null, source: 'seed' });
    expect(root().querySelector('[data-testid="not-in-sync"]')).toBeNull();
  });

  it('says the rows are behind when nothing was applied but the rules in use were written here', () => {
    show({ inSync: false, applied: null, source: 'user' });
    expect(root().querySelector('[data-testid="not-in-sync"]')).not.toBeNull();
  });

  it('shows no draft as none open, with a way to add a rule', () => {
    show({ view: 'draft' });
    expect(flat(section('Draft'))).toContain('None open');
    expect(buttonIn(section('Draft'), 'Add a rule')).toBeDefined();
  });

  it('shows what the draft changes from the rules in use: added, changed and removed', () => {
    const draft = ruleset({
      rules: [
        ...COMMON.slice(0, 2).map((r, i) => (i === 0 ? { ...r, category: 'transport' } : r)),
        ...COMMON.slice(3),
        rule('cab', 45, { category: 'transport' }),
      ],
    });
    show({ draft });
    const marks = cards('Draft').map((r) => [r.dataset['mark'], flat(r.querySelector('.ref'))]);
    expect(cards('Draft').map((r) => flat(r.querySelector('.mk')))).toEqual([
      '~Changed',
      '−Removed',
      '+Added',
    ]);
    expect(flat(cards('Draft')[1])).toContain('Was tried 3rd of 7 in the rules in use');
    expect(marks).toEqual([
      ['changed', 'rule-1'],
      ['removed', 'rule-3'],
      ['added', 'cab'],
    ]);
    expect(flat(section('Draft').querySelector('.meta'))).toContain('3 changes');
    expect(flat(section('Draft'))).toContain('The other 5 rules are as in the rules in use.');
  });

  it('says a draft the same as the rules in use has no changes and cannot be previewed', () => {
    show({ draft: ruleset({ rules: COMMON }) });
    expect(flat(section('Draft'))).toContain('The draft is the same as the rules in use.');
    expect(buttonIn(section('Draft'), 'Preview what changes')!.disabled).toBe(true);
  });

  it('names a category that only the draft has', () => {
    show({
      draft: ruleset({
        rules: COMMON,
        categories: [...ruleset().categories, category('dining', 'Dining out')],
      }),
    });
    expect(root().querySelector('[data-testid="new-categories"]')!.textContent).toContain(
      'Dining out',
    );
  });

  it('picks between the rules in use and the draft with chips, the draft showing how many changes wait', () => {
    show({ draft: ruleset({ rules: COMMON.slice(1) }) });
    expect(chip('Draft').getAttribute('aria-pressed')).toBe('true');
    expect(chip('In use').getAttribute('aria-pressed')).toBe('false');
    expect(flat(chip('Draft').querySelector('.cnt'))).toBe('1');
    expect(root().querySelector('section[aria-label="In use"]')).toBeNull();
    chip('In use').click();
    fixture.detectChanges();
    expect(chip('In use').getAttribute('aria-pressed')).toBe('true');
    expect(section('In use')).not.toBeNull();
    expect(root().querySelector('section[aria-label="Draft"]')).toBeNull();
    expect(chip('In use').querySelector('.cnt')).toBeNull();
  });

  it('shows no count on Draft when nothing waits in it', () => {
    show();
    expect(chip('Draft').querySelector('.cnt')).toBeNull();
    expect(chip('In use').getAttribute('aria-pressed')).toBe('true');
  });

  it('goes to the draft when a rule is saved into it', () => {
    show();
    click(section('In use'), 'Change');
    tick();
    TestBed.inject(Dialog).openDialogs[0].close(true);
    tick();
    http.match('/api/accounts');
    expect(chip('Draft').getAttribute('aria-pressed')).toBe('true');
  });

  it('stays where it is when the rule form is closed without saving', () => {
    show();
    click(section('In use'), 'Change');
    tick();
    TestBed.inject(Dialog).openDialogs[0].close(false);
    tick();
    http.match('/api/accounts');
    expect(chip('In use').getAttribute('aria-pressed')).toBe('true');
  });

  it('starts on the draft when the address asks for it', async () => {
    await TestBed.inject(Router).navigateByUrl('/?view=draft');
    const later = TestBed.createComponent(Rules);
    later.detectChanges();
    expect((later.componentInstance as unknown as { tab: () => string }).tab()).toBe('draft');
    http.match(() => true);
  });

  it('opens the rule form from Add a rule', () => {
    show();
    click(root(), 'Add a rule');
    tick();
    expect(flat(document.body.querySelector('app-rule-dialog h2'))).toBe('Add a rule');
    http.expectOne('/api/accounts');
  });

  it('opens a rule in use to change it, and the draft’s own version when it has one', () => {
    show();
    click(section('In use'), 'Change');
    tick();
    expect(flat(document.body.querySelector('app-rule-dialog h2'))).toBe('Change rule');
    expect((document.body.querySelector('#rule-ref') as HTMLInputElement).value).toBe('rule-1');
    http.expectOne('/api/accounts');
  });

  it('removes an added rule and puts a changed one back', () => {
    const draft = ruleset({
      rules: [{ ...COMMON[0], category: 'transport' }, ...COMMON.slice(1), rule('cab', 85)],
    });
    show({ draft });
    click(section('Draft'), 'Remove');
    const put = http.expectOne({ method: 'PUT', url: '/api/rules/4' });
    expect(put.request.body.ruleset.rules.map((r: Rule) => r.ref)).not.toContain('cab');
    put.flush(info(4, 'draft', { revision: 2 }));
    http.expectOne('/api/rules').flush(status({ rulesets: [info(4, 'draft'), info(3, 'active')] }));
    fixture.detectChanges();
    click(section('Draft'), 'Put back');
    const back = http.expectOne({ method: 'PUT', url: '/api/rules/4' });
    expect(back.request.body.ruleset.rules[0].category).toBe('food');
    back.flush(info(4, 'draft', { revision: 3 }));
    http.expectOne('/api/rules').flush(status());
  });

  it('asks before discarding the draft, and keeps it on a no', () => {
    show({ draft: ruleset({ rules: COMMON.slice(1) }) });
    click(section('Draft'), 'Discard the draft');
    expect(text()).toContain('Discard the draft and its 1 change?');
    click(section('Draft'), 'Keep it');
    expect(buttonIn(section('Draft'), 'Discard the draft')).toBeDefined();
    click(section('Draft'), 'Discard the draft');
    click(section('Draft'), 'Yes, discard');
    http
      .expectOne({ method: 'DELETE', url: '/api/rules/4' })
      .flush(null, { status: 204, statusText: 'No Content' });
    http.expectOne('/api/rules').flush(status());
    fixture.detectChanges();
    expect(flat(section('Draft'))).toContain('None open');
  });

  describe('keyboard focus', () => {
    const focused = () => flat(document.activeElement as HTMLElement);
    const press = (scope: ParentNode, label: string) => {
      buttonIn(scope, label)!.focus();
      click(scope, label);
      tick();
    };

    it('stays with the question about discarding, and returns when the draft is kept', () => {
      show({ draft: ruleset({ rules: COMMON.slice(1) }) });
      press(section('Draft'), 'Discard the draft');
      expect(focused()).toBe('Keep it');
      press(section('Draft'), 'Keep it');
      expect(focused()).toBe('Discard the draft');
    });

    it('goes to the Draft heading once the draft is discarded', () => {
      show({ draft: ruleset({ rules: COMMON.slice(1) }) });
      press(section('Draft'), 'Discard the draft');
      press(section('Draft'), 'Yes, discard');
      http
        .expectOne({ method: 'DELETE', url: '/api/rules/4' })
        .flush(null, { status: 204, statusText: 'No Content' });
      http.expectOne('/api/rules').flush(status());
      fixture.detectChanges();
      tick();
      expect(document.activeElement).toBe(section('Draft').querySelector('h2'));
    });

    it('goes to the Draft heading when a saved change takes its button away', () => {
      const one = ruleset({ rules: [rule('taxi', 10)] });
      show({ active: one, draft: one, view: 'in-use' });
      press(section('In use'), 'Change');
      http.expectOne('/api/accounts').flush([]);
      buttonIn(document.body.querySelector('app-rule-dialog')!, 'Save to the draft')!.click();
      http.expectOne({ method: 'PUT', url: '/api/rules/4' }).flush(info(4, 'draft', { revision: 2 }));
      http.expectOne('/api/rules').flush(status({ rulesets: [info(4, 'draft'), info(3, 'active')] }));
      fixture.detectChanges();
      tick();
      expect(document.activeElement).toBe(section('Draft').querySelector('h2'));
    });
  });

  it('previews a run of the active rules even with an open draft', () => {
    const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    show({ draft: ruleset({ rules: COMMON.slice(1) }), view: 'in-use' });
    click(section('In use'), 'Preview a run');
    http.expectOne({ method: 'POST', url: '/api/rules/3/dry-run?scope=active' }).flush({
      run: run(9, { ruleset_id: 3, from_ruleset_id: 3 }),
      changed: 1,
      skipped_manual: 0,
      aggregate_only: false,
      moves: [],
      unknown_key_rows: 0,
    });
    expect(go).toHaveBeenCalledWith(['/rules', 'preview', 9]);
  });

  it('previews the draft and goes to the preview', () => {
    const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    show({ draft: ruleset({ rules: COMMON.slice(1) }) });
    click(section('Draft'), 'Preview what changes');
    http.expectOne({ method: 'POST', url: '/api/rules/4/dry-run' }).flush({
      run: run(9),
      changed: 1,
      skipped_manual: 0,
      aggregate_only: false,
      moves: [],
      unknown_key_rows: 0,
    });
    expect(go).toHaveBeenCalledWith(['/rules', 'preview', 9]);
  });

  it('says why a preview did not run', () => {
    show({ draft: ruleset({ rules: COMMON.slice(1) }) });
    click(section('Draft'), 'Preview what changes');
    http
      .expectOne('/api/rules/4/dry-run')
      .flush(
        { detail: { code: 'run_busy', message: 'Run 5 is running.' } },
        { status: 409, statusText: 'x' },
      );
    fixture.detectChanges();
    expect(root().querySelector('.error')!.textContent).toContain('Run 5 is running.');
  });

  it('points to the import when there are no rules in use', () => {
    show({ none: true });
    expect(text()).toContain('There are no rules in use yet');
    expect(text()).toContain('rules_import');
    expect(buttonIn(root(), 'Add a rule')!.disabled).toBe(true);
  });

  it('offers a retry when the rules do not load', () => {
    http.expectOne('/api/accounts').flush([]);
    http.expectOne('/api/rules').flush('x', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    expect(text()).toContain('Could not load the rules.');
    click(root(), 'Retry');
    http.expectOne('/api/rules');
  });

  it('tells the person when a removal is refused', () => {
    const draft = ruleset({ rules: [...COMMON, rule('cab', 85)] });
    show({ draft });
    click(section('Draft'), 'Remove');
    http
      .expectOne('/api/rules/4')
      .flush(
        { detail: { code: 'stale_ruleset', message: 'The draft was edited.' } },
        { status: 409, statusText: 'x' },
      );
    fixture.detectChanges();
    expect(root().querySelector('.error')!.textContent).toContain('The draft was edited.');
    expect(TestBed.inject(Snackbar).current()).toBeNull();
  });

  describe('while a job walks an apply', () => {
    beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }));
    afterEach(() => {
      fixture.destroy();
      vi.useRealTimers();
    });

    const open = (state: 'running' | 'pending' | 'completed') => {
      http.expectOne('/api/accounts').flush([]);
      http
        .expectOne('/api/rules')
        .flush(status({ run: run(10, { kind: 'apply', state, dry_run_id: 9, rows_seen: 50 }) }));
      http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset({ rules: COMMON })));
      fixture.detectChanges();
    };

    it('shows how far it has got, above the rules', () => {
      open('running');
      http
        .expectOne('/api/rules/runs/10')
        .flush(run(10, { kind: 'apply', state: 'running', dry_run_id: 9, rows_seen: 50 }));
      http.expectOne('/api/rules/runs/9').flush(run(9, { rows_seen: 200 }));
      fixture.detectChanges();
      expect(flat(section('Apply in progress'))).toContain('An apply is running');
      expect(flat(section('Apply in progress'))).toContain('50 of 200 transactions checked');
    });

    it('reads the rules again and says so when it ends', () => {
      open('running');
      http
        .expectOne('/api/rules/runs/10')
        .flush(run(10, { kind: 'apply', state: 'completed', dry_run_id: 9, rows_seen: 200 }));
      http.expectOne('/api/rules/runs/9').flush(run(9, { rows_seen: 200 }));
      http.expectOne('/api/rules').flush(status());
      http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset({ rules: COMMON })));
      fixture.detectChanges();
      expect(root().querySelector('[data-testid="walking"]')).toBeNull();
      expect(TestBed.inject(Snackbar).current()?.text).toBe('Done.');
    });

    it('shows nothing when no run is in flight', () => {
      show();
      expect(root().querySelector('[data-testid="walking"]')).toBeNull();
    });
  });
});
