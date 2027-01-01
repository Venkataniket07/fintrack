import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { RulesService } from '../../rules.service';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { buttonIn, choose, flat, tick, type } from '../../testing/dialog-helpers';
import { full, info, ruleset, status } from '../../testing/rules-fixture';
import { CategoryDialog, keyOf } from './category-dialog';

describe('keyOf', () => {
  it('makes a key from a name', () => {
    expect(keyOf('Dining out')).toBe('dining_out');
    expect(keyOf('  Café & Bar! ')).toBe('caf_bar');
    expect(keyOf('2 wheelers')).toBe('');
    expect(keyOf('')).toBe('');
  });
});

describe('Category dialog', () => {
  let http: HttpTestingController;
  let closed: unknown[];

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    const svc = TestBed.inject(RulesService);
    svc.active.set(full(info(3, 'active'), ruleset()));
    svc.draft.set(full(info(4, 'draft'), ruleset()));
    svc.status.set(status());
    closed = [];
    const ref = TestBed.inject(Dialog).open<string>(CategoryDialog, {
      ...FRAME_CONFIG,
      closeOnNavigation: false,
    });
    ref.closed.subscribe((v) => closed.push(v));
    tick();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const body = () => document.body.querySelector('app-category-dialog') as HTMLElement;
  const input = (id: string) => body().querySelector<HTMLInputElement>(`#${id}`)!;
  const errors = () => [...body().querySelectorAll('.error')].map((e) => flat(e));

  it('asks before Cancel loses a name, and closes at once on Yes', () => {
    type(input('cat-label'), 'Dining out');
    buttonIn(body(), 'Cancel')!.click();
    tick();
    expect(flat(body())).toContain('Close and lose what you typed?');
    buttonIn(body(), 'Yes, close')!.click();
    tick();
    expect(TestBed.inject(Dialog).openDialogs).toHaveLength(0);
  });

  it('closes on browser Back when pristine and asks when dirty', () => {
    window.dispatchEvent(new PopStateEvent('popstate'));
    tick();
    expect(TestBed.inject(Dialog).openDialogs).toHaveLength(0);

    const ref = TestBed.inject(Dialog).open<string>(CategoryDialog, {
      ...FRAME_CONFIG,
      closeOnNavigation: false,
    });
    tick();
    type(input('cat-label'), 'Dining out');
    window.dispatchEvent(new PopStateEvent('popstate'));
    tick();
    expect(TestBed.inject(Dialog).openDialogs).toHaveLength(1);
    expect(flat(body())).toContain('Close and lose what you typed?');
    buttonIn(body(), 'Keep editing')!.click();
    tick();
    expect(TestBed.inject(Dialog).openDialogs).toHaveLength(1);
    expect(flat(body())).not.toContain('Close and lose');
    ref.close();
  });

  it('makes the key from the name until the key is typed over', () => {
    type(input('cat-label'), 'Dining out');
    expect(input('cat-key').value).toBe('dining_out');
    type(input('cat-key'), 'eating');
    type(input('cat-label'), 'Dining out, late');
    expect(input('cat-key').value).toBe('eating');
  });

  it('refuses a missing name, a bad key and a key the draft has', () => {
    buttonIn(body(), 'Add to the draft')!.click();
    tick();
    expect(errors()).toEqual([
      'Give the category a name.',
      'Start with a letter; then lower-case letters, digits or _.',
    ]);
    type(input('cat-label'), 'Food');
    expect(errors()).toContain("The draft already has a category 'food'.");
    http.expectNone('/api/rules/4');
  });

  it('adds the category to the draft and gives its key back', () => {
    type(input('cat-label'), 'Dining out');
    choose(body().querySelector<HTMLSelectElement>('#cat-kind')!, 'expense');
    (body().querySelector('input[type="checkbox"]') as HTMLInputElement).click();
    buttonIn(body(), 'Add to the draft')!.click();
    tick();
    const put = http.expectOne({ method: 'PUT', url: '/api/rules/4' });
    expect(put.request.body.ruleset.categories.at(-1)).toEqual({
      key: 'dining_out',
      label: 'Dining out',
      kind: 'expense',
      exclude_from_spend: true,
    });
    put.flush(info(4, 'draft', { revision: 2 }));
    http.expectOne('/api/rules');
    tick();
    expect(closed).toEqual(['dining_out']);
  });

  it('says why it was not added and stays open', () => {
    type(input('cat-label'), 'Dining out');
    buttonIn(body(), 'Add to the draft')!.click();
    http
      .expectOne('/api/rules/4')
      .flush(
        { detail: { code: 'stale_ruleset', message: 'The draft was edited.' } },
        { status: 409, statusText: 'x' },
      );
    tick();
    expect(errors()).toEqual(['The draft was edited.']);
    expect(closed).toEqual([]);
  });
});
