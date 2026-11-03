import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Party } from '../../models/party';
import { formatInr } from '../../shared/inr';
import { buttonIn, choose, flat, tick, type } from '../../testing/dialog-helpers';
import { party } from '../../testing/party-fixture';
import { People } from './people';

describe('People page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<People>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [People],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(People);
    fixture.detectChanges();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    // The offers are read beside the list; the tests about the list leave them unanswered.
    http.match('/api/parties/same-business').forEach((r) => r.flush({ items: [] }));
    http.verify();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => flat(root());
  const rows = () => [...root().querySelectorAll('tbody tr')];
  const names = () => rows().map((r) => r.querySelector('th')?.textContent?.trim());

  function show(items: Party[]) {
    http.expectOne('/api/parties').flush({ items });
    fixture.detectChanges();
  }

  const me = () => party({ id: 9, kind: 'self', name: 'Self' });
  const shop = () => party({ id: 1, name: 'Test Shop', count: 4, debit_paise: 123450, credit_paise: 0, aliases: 3 });
  const amy = () => party({ id: 2, kind: 'person', name: 'Amy Test', count: 2, debit_paise: 1000, credit_paise: 250000, aliases: 1 });
  const bob = () => party({ id: 3, kind: 'person', name: 'Bob Test' });

  const cells = (name: string) => [...rowOf(name).children].slice(0, 5).map((c) => flat(c));
  const rowOf = (name: string) => rows().find((r) => r.querySelector('th')?.textContent?.trim() === name)!;
  const dialog = (tag: string) => document.querySelector(tag) as HTMLElement | null;

  function open(name: string, label: 'Rename' | 'Merge…') {
    buttonIn(rowOf(name), label)!.click();
    tick();
    fixture.detectChanges();
  }

  describe('states', () => {
    it('says it is loading while the request is out', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading people');
      http.expectOne('/api/parties').flush({ items: [] });
    });

    it('says what to do when there is nobody, and does not count you', () => {
      show([me()]);
      expect(text()).toContain('No people or payees yet');
      expect(root().querySelector('a')?.getAttribute('href')).toBe('/imports');
      expect(root().querySelector('table')).toBeNull();
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/parties').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not load people');
      buttonIn(root(), 'Retry')!.click();
      show([shop()]);
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(names()).toEqual(['Test Shop']);
    });
  });

  describe('list', () => {
    it('shows name, type, rows and the raw debit and credit totals, and leaves you out', () => {
      show([me(), amy(), shop()]);
      expect(names()).toEqual(['Amy Test', 'Test Shop']);
      expect(cells('Amy Test')).toEqual(['Amy Test', 'Person', '2', formatInr(1000), formatInr(250000)]);
      expect(cells('Test Shop')).toEqual(['Test Shop', 'Payee', '4', formatInr(123450), formatInr(0)]);
      expect(text()).toContain('Showing 2 of 2');
    });

    it('names the person on each button, for a screen reader', () => {
      show([amy()]);
      expect(root().querySelector('button[aria-label="Rename Amy Test"]')).not.toBeNull();
      expect(root().querySelector('button[aria-label="Merge Amy Test into another"]')).not.toBeNull();
    });

    it('searches by name in any case', () => {
      show([amy(), bob(), shop()]);
      type(root().querySelector<HTMLInputElement>('#people-search')!, 'tEsT s');
      fixture.detectChanges();
      expect(names()).toEqual(['Test Shop']);
      expect(text()).toContain('Showing 1 of 1');
      type(root().querySelector<HTMLInputElement>('#people-search')!, 'nobody');
      fixture.detectChanges();
      expect(root().querySelector('table')).toBeNull();
      expect(text()).toContain('Nobody matches');
    });

    it('filters by type, offering only the types that exist', () => {
      show([amy(), shop()]);
      const select = root().querySelector<HTMLSelectElement>('#people-kind')!;
      expect([...select.options].map((o) => o.textContent?.trim())).toEqual(['Everyone', 'People', 'Payees']);
      choose(select, 'person');
      fixture.detectChanges();
      expect(names()).toEqual(['Amy Test']);
    });

    it('offers no type filter when there is only one type', () => {
      show([shop()]);
      expect(root().querySelector('#people-kind')).toBeNull();
    });

    it('shows 25 at a time and more on request', () => {
      show(Array.from({ length: 30 }, (_, i) => party({ id: i + 1, name: `Test Payee ${String(i).padStart(2, '0')}` })));
      expect(rows().length).toBe(25);
      expect(text()).toContain('Showing 25 of 30');
      buttonIn(root(), 'Show more')!.click();
      fixture.detectChanges();
      expect(rows().length).toBe(30);
      expect(buttonIn(root(), 'Show more')).toBeUndefined();
    });
  });

  describe('rename', () => {
    it('renames in a dialog and the row and a notice show it', () => {
      show([amy(), shop()]);
      open('Test Shop', 'Rename');
      const d = dialog('app-rename-party')!;
      const input = d.querySelector<HTMLInputElement>('#party-name')!;
      expect(input.value).toBe('Test Shop');
      type(input, '  Alpha Shop ');
      buttonIn(d, 'Save')!.click();
      const req = http.expectOne('/api/parties/1');
      expect(req.request.method).toBe('PATCH');
      expect(req.request.body).toEqual({ name: '  Alpha Shop ' });
      req.flush({ ...shop(), name: 'Alpha Shop' });
      tick();
      fixture.detectChanges();
      expect(dialog('app-rename-party')).toBeNull();
      expect(names()).toEqual(['Alpha Shop', 'Amy Test']);
      expect(text()).toContain('Renamed to Alpha Shop.');
    });

    it('keeps the dialog open and says why when the name is refused', () => {
      show([amy(), bob()]);
      open('Bob Test', 'Rename');
      const d = dialog('app-rename-party')!;
      type(d.querySelector<HTMLInputElement>('#party-name')!, 'amy test');
      buttonIn(d, 'Save')!.click();
      http
        .expectOne('/api/parties/3')
        .flush({ detail: { code: 'name_taken', message: 'Another person has that name. Merge them instead.' } }, { status: 409, statusText: 'Conflict' });
      tick();
      expect(flat(d.querySelector('[role="alert"]'))).toBe('Another person has that name. Merge them instead.');
      expect(d.querySelector('#party-name')?.getAttribute('aria-invalid')).toBe('true');
      expect(names()).toEqual(['Amy Test', 'Bob Test']);
      expect(buttonIn(d, 'Save')!.disabled).toBe(false);
    });

    it('will not send a blank name', () => {
      show([shop()]);
      open('Test Shop', 'Rename');
      const d = dialog('app-rename-party')!;
      type(d.querySelector<HTMLInputElement>('#party-name')!, '   ');
      expect(buttonIn(d, 'Save')!.disabled).toBe(true);
    });

    it('cancels without a request', () => {
      show([shop()]);
      open('Test Shop', 'Rename');
      buttonIn(dialog('app-rename-party')!, 'Cancel')!.click();
      tick();
      expect(dialog('app-rename-party')).toBeNull();
    });
  });

  describe('merge', () => {
    const optionsOf = (d: HTMLElement) =>
      [...d.querySelectorAll<HTMLOptionElement>('#merge-into option')].slice(1).map((o) => flat(o));

    it('lists every other party but you as a target, with its type and rows', () => {
      show([me(), amy(), shop()]);
      open('Amy Test', 'Merge…');
      // a person only merges into another person, so with one person there is no target
      expect(flat(dialog('app-merge-party'))).toContain('There is no other person to merge into');

      TestBed.inject(Dialog).closeAll();
      tick();
      open('Test Shop', 'Merge…');
      expect(optionsOf(dialog('app-merge-party')!)).toEqual(['Amy Test (Person, 2 rows)']);
    });

    it('offers only persons as targets for a person', () => {
      show([amy(), bob(), shop()]);
      open('Amy Test', 'Merge…');
      expect(optionsOf(dialog('app-merge-party')!)).toEqual(['Bob Test (Person, 0 rows)']);
    });

    it('says what will move, before anything is sent, and that it can be undone', () => {
      show([amy(), shop()]);
      open('Test Shop', 'Merge…');
      const d = dialog('app-merge-party')!;
      expect(buttonIn(d, 'Review merge')!.disabled).toBe(true);
      expect(d.querySelector('.warn')).toBeNull();
      choose(d.querySelector<HTMLSelectElement>('#merge-into')!, '2');
      const w = flat(d.querySelector('.warn'));
      expect(w).toContain('4 rows and 3 aliases move to Amy Test.');
      expect(w).toContain('Test Shop is removed. Amy Test keeps its name and type.');
      expect(w).toContain('You see both sides first, and can undo it right after.');
      expect(w).not.toContain('cannot be undone');
      expect(buttonIn(d, 'Review merge')!.disabled).toBe(false);
    });

    it('opens the review of both sides instead of merging, and merges only on Confirm there', () => {
      show([amy(), shop()]);
      open('Test Shop', 'Merge…');
      const d = dialog('app-merge-party')!;
      choose(d.querySelector<HTMLSelectElement>('#merge-into')!, '2');
      buttonIn(d, 'Review merge')!.click();
      tick();
      http.expectNone('/api/parties/1/merge');
      expect(dialog('app-merge-party')).toBeNull();
      const review = dialog('app-merge-review')!;
      expect(flat(review.closest('[role="dialog"]')!.querySelector('#dialog-frame-title'))).toBe(
        'Merge “Test Shop” into “Amy Test”',
      );
      http.expectOne('/api/parties/1/merge-preview?into=2').flush({ series_before: 0, series_after: 0, shared: [] });
      http.expectOne((r) => r.url === '/api/transactions' && r.params.get('party_id') === '1').flush({ items: [], total: 4, limit: 3, offset: 0 });
      tick();
      buttonIn(review, 'Confirm merge')!.click();
      const req = http.expectOne('/api/parties/1/merge');
      expect(req.request.body).toEqual({ into: 2 });
      req.flush({ ...amy(), count: 6, debit_paise: 124450, aliases: 4, merge_id: 7 });
      tick();
      fixture.detectChanges();
      expect(dialog('app-merge-review')).toBeNull();
      expect(names()).toEqual(['Amy Test']);
      expect(cells('Amy Test')).toEqual(['Amy Test', 'Person', '6', formatInr(124450), formatInr(250000)]);
      expect(text()).toContain('Merged Test Shop into Amy Test.');
    });
  });

  describe('May be one', () => {
    const offer = (sourceId: number, sourceName: string) => ({
      business_key: 'test_shop',
      business_name: 'Test Shop',
      source: party({ id: sourceId, name: sourceName, count: 3, debit_paise: 29700 }),
      target: party({ id: 1, name: 'Test Shop', count: 4 }),
    });
    const card = () => root().querySelector('section.offers') as HTMLElement | null;

    function showWith(offers: ReturnType<typeof offer>[]) {
      http.expectOne('/api/parties').flush({ items: [shop(), amy()] });
      http.expectOne('/api/parties/same-business').flush({ items: offers });
      fixture.detectChanges();
    }

    it('is not shown when no payees may be one', () => {
      showWith([]);
      expect(card()).toBeNull();
      expect(text()).not.toContain('May be one');
    });

    it('is not shown, and the list still works, when the offers cannot be loaded', () => {
      http.expectOne('/api/parties').flush({ items: [shop(), amy()] });
      http.expectOne('/api/parties/same-business').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(card()).toBeNull();
      expect(names()).toEqual(['Test Shop', 'Amy Test']);
    });

    it('lists each offer with how many are waiting and why it was made', () => {
      showWith([offer(5, 'Test Shop Old One'), offer(6, 'Test Shop Old Two')]);
      expect(flat(card()!.querySelector('h2'))).toBe('May be one');
      expect(flat(card()!.querySelector('app-badge'))).toBe('2 to review');
      const items = [...card()!.querySelectorAll('.offer')].map((o) => flat(o));
      expect(items[0]).toContain('“Test Shop Old One” and “Test Shop” may be one business');
      expect(items[0]).toContain('Both are old payees of Test Shop.');
    });

    it('opens the review of both sides for the offer chosen, and merges nothing', () => {
      showWith([offer(5, 'Test Shop Old One')]);
      buttonIn(card()!, 'Review both sides')!.click();
      tick();
      expect(flat(dialog('app-merge-review')!.closest('[role="dialog"]')!.querySelector('#dialog-frame-title'))).toBe(
        '“Test Shop Old One” and “Test Shop” may be one business',
      );
      http.expectOne('/api/parties/5/merge-preview?into=1').flush({ series_before: 0, series_after: 0, shared: [] });
      http.expectOne((r) => r.url === '/api/transactions' && r.params.get('party_id') === '5').flush({ items: [], total: 3, limit: 3, offset: 0 });
      http.expectOne((r) => r.url === '/api/transactions' && r.params.get('party_id') === '1').flush({ items: [], total: 4, limit: 3, offset: 0 });
      http.expectNone('/api/parties/5/merge');
    });

    it('names each button for its offer, so a screen reader can tell them apart', () => {
      showWith([offer(5, 'Test Shop Old One')]);
      expect(card()!.querySelector('button')!.getAttribute('aria-label')).toBe(
        'Review “Test Shop Old One” and “Test Shop”',
      );
    });
  });
});
