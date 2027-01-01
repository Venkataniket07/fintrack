import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Rule } from '../../models/rules';
import { RulesService } from '../../rules.service';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { Snackbar } from '../../shared/snackbar';
import { buttonIn, choose, flat, tick, type } from '../../testing/dialog-helpers';
import { full, info, rule, ruleset, status } from '../../testing/rules-fixture';
import { RuleDialog, RuleDialogData } from './rule-dialog';

describe('Rule dialog', () => {
  let http: HttpTestingController;
  let svc: RulesService;
  let closed: unknown[];

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    svc = TestBed.inject(RulesService);
    svc.active.set(full(info(3, 'active'), ruleset()));
    svc.status.set(status());
    closed = [];
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  function open(data: RuleDialogData = { rule: null, editing: null }) {
    const ref = TestBed.inject(Dialog).open<boolean>(RuleDialog, {
      ...FRAME_CONFIG,
      closeOnNavigation: false,
      data,
    });
    ref.closed.subscribe((v) => closed.push(v));
    tick();
    http.expectOne('/api/accounts').flush([{ id: 1, name: 'Test Account One' }]);
    tick();
  }

  const body = () => document.body.querySelector('app-rule-dialog') as HTMLElement;
  const input = (id: string) => body().querySelector<HTMLInputElement>(`#${id}`)!;
  // The selects of a test, by what they are for; `n` is which test.
  const pick = (label: string, n = 0) =>
    body().querySelectorAll<HTMLSelectElement>(`select[aria-label="${label}"]`)[n];
  const errors = () => [...body().querySelectorAll('.error')].map((e) => flat(e));
  const addWord = (word: string) => {
    const box = body().querySelector<HTMLInputElement>('input.add')!;
    box.value = word;
    box.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    tick();
  };
  const save = () => {
    buttonIn(body(), 'Save to the draft')!.click();
    tick();
  };

  it('starts a new rule at the next free order, and shows what is missing when saved empty', () => {
    open();
    expect(flat(body().querySelector('h2'))).toBe('Add a rule');
    expect(input('rule-priority').value).toBe('30');
    save();
    expect(errors()).toContain('Give the rule a name.');
    expect(errors()).toContain('Choose a category.');
    expect(errors()).toContain('Add at least one value.');
    http.expectNone('/api/rules/drafts');
  });

  describe('closing with something typed', () => {
    const open_ = () => TestBed.inject(Dialog).openDialogs.length;
    const escape = () => {
      input('rule-ref').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27, bubbles: true }));
      tick();
    };
    const backdrop = () => {
      document.querySelector<HTMLElement>('.ft-dialog-backdrop')!.click();
      tick();
    };
    const back = () => {
      window.dispatchEvent(new PopStateEvent('popstate'));
      tick();
    };
    const closers: [string, () => void][] = [
      ['Cancel', () => buttonIn(body(), 'Cancel')!.click()],
      ['Close', () => body().querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click()],
      ['Escape', escape],
      ['the backdrop', backdrop],
      ['browser Back', back],
    ];

    it.each(closers)('closes on %s at once when nothing was typed', (_, press) => {
      open();
      press();
      tick();
      expect(open_()).toBe(0);
    });

    it.each(closers)('asks first on %s, and keeps the form on Keep editing', (_, press) => {
      open();
      type(input('rule-ref'), 'taxi');
      press();
      tick();
      expect(flat(body())).toContain('Close and lose what you typed?');
      buttonIn(body(), 'Keep editing')!.click();
      tick();
      expect(open_()).toBe(1);
      expect(input('rule-ref').value).toBe('taxi');
      expect(flat(body())).not.toContain('Close and lose');
    });

    it('closes on Yes, close', () => {
      open();
      type(input('rule-ref'), 'taxi');
      buttonIn(body(), 'Cancel')!.click();
      tick();
      buttonIn(body(), 'Yes, close')!.click();
      tick();
      expect(open_()).toBe(0);
    });

    it('counts a word still in its box', () => {
      open();
      body().querySelector<HTMLInputElement>('input.add')!.value = 'uber';
      escape();
      expect(open_()).toBe(1);
    });
  });

  it('draws its choices in the shared dropdown, not the native select', () => {
    open();
    const category = body().querySelector<HTMLSelectElement>('#rule-category')!;
    expect(category.classList.contains('sel-native')).toBe(true);
    expect(category.parentElement!.querySelector('button.sel-btn')).not.toBeNull();
    for (const select of body().querySelectorAll('select')) {
      expect(select.classList.contains('sel-native')).toBe(true);
    }
    // The group's "all of these" and the test's "what to look at" and "how" are drawn the same way.
    expect(body().querySelectorAll('button.sel-btn').length).toBe(
      body().querySelectorAll('select').length,
    );
  });

  it('makes the draft from the rules in use and saves the rule into it, then closes', () => {
    open();
    type(input('rule-ref'), 'cab-rides');
    choose(body().querySelector<HTMLSelectElement>('#rule-category')!, 'transport');
    addWord('uber');
    addWord('ola');
    save();
    http
      .expectOne({ method: 'POST', url: '/api/rules/drafts' })
      .flush(info(4, 'draft'), { status: 201, statusText: 'Created' });
    http.expectOne('/api/rules/4').flush(full(info(4, 'draft'), ruleset()));
    const put = http.expectOne({ method: 'PUT', url: '/api/rules/4' });
    const saved = put.request.body.ruleset.rules.find((r: Rule) => r.ref === 'cab-rides');
    expect(saved).toEqual({
      ref: 'cab-rides',
      priority: 30,
      category: 'transport',
      refund_eligible: false,
      when: {
        op: 'any',
        items: [
          { op: 'contains_word', field: 'narration', value: 'uber' },
          { op: 'contains_word', field: 'narration', value: 'ola' },
        ],
      },
    });
    put.flush(info(4, 'draft', { revision: 2 }));
    http.expectOne('/api/rules').flush(status());
    tick();
    expect(closed).toEqual([true]);
    expect(TestBed.inject(Snackbar).current()?.text).toBe('Saved to the draft.');
  });

  it('writes an amount in paise and a direction as chosen', () => {
    open();
    type(input('rule-ref'), 'big-spend');
    choose(body().querySelector<HTMLSelectElement>('#rule-category')!, 'food');
    choose(pick('What to look at'), 'amount');
    choose(pick('How'), 'gte');
    type(
      body().querySelector<HTMLInputElement>('input[aria-label="Amount in rupees"]')!,
      '5000.50',
    );
    buttonIn(body(), '+ Add a test')!.click();
    tick();
    choose(pick('What to look at', 1), 'direction');
    save();
    http
      .expectOne('/api/rules/drafts')
      .flush(info(4, 'draft'), { status: 201, statusText: 'Created' });
    http.expectOne('/api/rules/4').flush(full(info(4, 'draft'), ruleset()));
    const put = http.expectOne({ method: 'PUT', url: '/api/rules/4' });
    expect(put.request.body.ruleset.rules.find((r: Rule) => r.ref === 'big-spend').when).toEqual({
      op: 'all',
      items: [
        { op: 'gte', field: 'amount', value: 500050 },
        { op: 'equals', field: 'direction', value: 'debit' },
      ],
    });
    put.flush(info(4, 'draft', { revision: 2 }));
    http.expectOne('/api/rules');
  });

  it('opens a rule in use as a change, with its values, and saves it over itself in the draft', () => {
    svc.draft.set(full(info(4, 'draft'), ruleset()));
    open({ rule: rule('swiggy', 10), editing: 'swiggy' });
    expect(flat(body().querySelector('h2'))).toBe('Edit rule');
    expect(input('rule-ref').value).toBe('swiggy');
    expect(flat(body().querySelector('.chip-word'))).toContain('swiggy');
    addWord('zomato');
    save();
    const put = http.expectOne({ method: 'PUT', url: '/api/rules/4' });
    const rules = put.request.body.ruleset.rules as Rule[];
    expect(rules.map((r) => r.ref)).toEqual(['swiggy', 'bigbasket']);
    expect(rules[0].when).toMatchObject({ op: 'any' });
    put.flush(info(4, 'draft', { revision: 2 }));
    http.expectOne('/api/rules');
  });

  it('calls a rule in use that is not in the draft yet a change', () => {
    open({ rule: rule('swiggy', 10), editing: 'swiggy' });
    expect(flat(body().querySelector('h2'))).toBe('Change rule');
    expect(buttonIn(body(), 'Remove from the draft')).toBeUndefined();
  });

  it('refuses a name or order another rule has', () => {
    open();
    type(input('rule-ref'), 'swiggy');
    type(input('rule-priority'), '10');
    addWord('x');
    save();
    expect(errors()).toContain('Another rule is called swiggy.');
    expect(errors()).toContain('10 is the order of another rule.');
    http.expectNone('/api/rules/drafts');
  });

  it('puts the API’s refusal beside the field it names', () => {
    svc.draft.set(full(info(4, 'draft'), ruleset()));
    open();
    type(input('rule-ref'), 'cab');
    choose(body().querySelector<HTMLSelectElement>('#rule-category')!, 'food');
    addWord('uber');
    save();
    http.expectOne('/api/rules/4').flush(
      {
        detail: {
          code: 'invalid_ruleset',
          message: "rules.2.category: unknown category 'dining'",
        },
      },
      { status: 422, statusText: 'x' },
    );
    tick();
    expect(errors()).toContain("unknown category 'dining'");
    expect(closed).toEqual([]);
  });

  it('says where in the order the rule would be tried', () => {
    open();
    const around = () => flat(body().querySelector('[data-testid="around"]'));
    expect(around()).toBe('Tried last, after 20 bigbasket.');
    type(input('rule-priority'), '15');
    tick();
    expect(around()).toBe('Tried after 10 swiggy and before 20 bigbasket.');
    type(input('rule-priority'), '5');
    tick();
    expect(around()).toBe('Tried first, before 10 swiggy.');
    type(input('rule-priority'), '10');
    tick();
    expect(body().querySelector('[data-testid="around"]')).toBeNull();
  });

  it('says the draft changed elsewhere and reads it again on Reload', () => {
    svc.draft.set(full(info(4, 'draft'), ruleset()));
    open();
    type(input('rule-ref'), 'cab');
    choose(body().querySelector<HTMLSelectElement>('#rule-category')!, 'food');
    addWord('uber');
    save();
    http
      .expectOne('/api/rules/4')
      .flush(
        { detail: { code: 'stale_ruleset', message: 'edited' } },
        { status: 409, statusText: 'x' },
      );
    tick();
    expect(flat(body())).toContain('The draft changed somewhere else.');
    buttonIn(body(), 'Reload')!.click();
    http
      .expectOne('/api/rules')
      .flush(status({ rulesets: [info(4, 'draft', { revision: 2 }), info(3, 'active')] }));
    http.expectOne('/api/rules/3').flush(full(info(3, 'active'), ruleset()));
    http.expectOne('/api/rules/4').flush(full(info(4, 'draft', { revision: 2 }), ruleset()));
  });

  it('removes a rule from the draft', () => {
    svc.draft.set(full(info(4, 'draft'), ruleset()));
    open({ rule: rule('swiggy', 10), editing: 'swiggy' });
    buttonIn(body(), 'Remove from the draft')!.click();
    tick();
    const put = http.expectOne({ method: 'PUT', url: '/api/rules/4' });
    expect(put.request.body.ruleset.rules.map((r: Rule) => r.ref)).toEqual(['bigbasket']);
    put.flush(info(4, 'draft', { revision: 2 }));
    http.expectOne('/api/rules');
    tick();
    expect(closed).toEqual([true]);
  });

  it('offers the accounts for a test of the account', () => {
    open();
    choose(pick('What to look at'), 'account');
    tick();
    const options = [...pick('Value').querySelectorAll('option')].map((o) => flat(o));
    expect(options).toEqual(['Choose an account', 'Test Account One']);
  });

  it('lets nested groups go down to the limit and no further', () => {
    open();
    buttonIn(body(), '+ Add a group')!.click();
    tick();
    // The deepest group comes first in the page.
    const addGroup = () =>
      [...body().querySelectorAll<HTMLButtonElement>('button')].filter(
        (b) => flat(b) === '+ Add a group',
      )[0];
    addGroup().click();
    tick();
    expect(body().querySelectorAll('app-condition-group')).toHaveLength(3);
    expect(addGroup().disabled).toBe(true);
  });
});
