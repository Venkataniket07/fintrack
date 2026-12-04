import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Injector } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { Person, PersonFit } from '../../models/person';
import { PeopleService } from '../../people.service';
import { Transaction } from '../../models/transaction';
import { account } from '../../testing/account-fixture';
import { buttonIn, choose, flat, tick, type } from '../../testing/dialog-helpers';
import { category, person, similarRows, txn } from '../../testing/transaction-fixture';
import { link } from '../../testing/transfer-fixture';
import { FRAME_CONFIG } from '../dialog-frame';
import { Snackbar } from '../snackbar';
import { TransactionsService } from '../../transactions.service';
import { TxDetail } from './tx-detail';

const CATS = [category(), category({ key: 'refund', label: 'Refund', kind: 'income' })];
const PEOPLE = [person({ id: 1, name: 'Test Person One' }), person({ id: 2, name: 'Test Person Two' })];

describe('TxDetail', () => {
  let http: HttpTestingController;
  let svc: TransactionsService;
  let changed: ReturnType<typeof vi.fn>;
  let reload: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: 'transfers', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    svc = TestBed.inject(TransactionsService);
    changed = vi.fn();
    reload = vi.fn();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const d = () => document.querySelector('app-tx-detail') as HTMLElement;
  const button = (label: string) => buttonIn(d(), label);
  // The value beside a label in the bank's own columns.
  const fact = (label: string) =>
    flat([...d().querySelectorAll('dt')].find((t) => t.textContent?.trim() === label)?.nextElementSibling);
  const text = () => flat(d());
  const notice = () => flat(d().querySelector('.stamp'));
  const alert = () => flat(d().querySelector('[role="alert"]'));
  const panel = () => d().querySelector('app-similar-panel');
  const categoryList = () => d().querySelector<HTMLSelectElement>('[data-category-select]')!;
  const personList = () => d().querySelector<HTMLSelectElement>('#d-person-pick')!;
  const optionTexts = (list: HTMLSelectElement) => [...list.querySelectorAll('option')].map((o) => o.textContent?.trim());
  const noteBox = () => d().querySelector<HTMLTextAreaElement>('#d-note-text')!;
  // The note is sent when typing has stopped for the pause; these specs fake the timers for that.
  const pause = () => vi.advanceTimersByTime(800);
  const checks = () => [...(panel()?.querySelectorAll<HTMLInputElement>('input[type="checkbox"]') ?? [])];
  const applyButton = () => panel()!.querySelector<HTMLButtonElement>('button.apply')!;

  // Opens the dialog for a row the list holds; the dialog asks for the people on start.
  function open(row: Transaction = txn(), people: Person[] = PEOPLE, fits: PersonFit[] | 'fail' = []) {
    svc.items.set([row]);
    TestBed.inject(AccountsService).accounts.set([account(), account({ id: 2, name: 'Test Current' })]);
    TestBed.inject(CategoriesService).categories.set(CATS);
    TestBed.inject(Dialog).open(TxDetail, {
      data: { row, changed, reload },
      injector: TestBed.inject(Injector),
      ...FRAME_CONFIG,
    });
    http.expectOne('/api/people').flush({ items: people });
    // A row with no person asks which people its name fits.
    if (row.person_id === null) {
      const ask = http.expectOne(`/api/people/row-suggestions/${row.id}`);
      if (fits === 'fail') ask.flush('down', { status: 500, statusText: 'Server Error' });
      else ask.flush({ items: fits });
    }
    // A row with a payee asks for the payee's other payments; these specs are not about them.
    if (row.payee_id !== null) {
      http
        .expectOne((r) => r.params.get('party_id') === String(row.payee_id))
        .flush({ items: [], total: 0, limit: 4, offset: 0 });
    }
    tick();
  }

  describe('what it shows', () => {
    it('names the row, with its date, account and signed amount', () => {
      open(txn({ description: 'Test Shop Two', txn_date: '2026-03-05', amount_paise: 12_345, channel: null }));
      expect(flat(d().querySelector('.tx-head h3'))).toBe('Test Shop Two');
      expect(flat(d().querySelector('.when'))).toBe('05 Mar 2026 · paid from Test Savings');
      expect(flat(d().querySelector('.amount'))).toBe('−₹123.45 Dr');
    });

    it('says a credit came into the account, and names the channel', () => {
      open(txn({ direction: 'credit', channel: 'UPI' }));
      expect(flat(d().querySelector('.when'))).toBe('05 Mar 2026 · into Test Savings · UPI');
    });

    it('puts the initials in the circle, a transfer mark for a row in a transfer, and the person tint', () => {
      open(txn({ description: 'Test Shop Two' }));
      expect(flat(d().querySelector('.av'))).toBe('TS');
      expect(d().querySelector('.av')?.hasAttribute('data-person')).toBe(false);
      TestBed.inject(Dialog).closeAll();
      tick();
      open(txn({ transfer_link_id: 5, transfer_status: 'suggested' }));
      expect(d().querySelector('.av app-icon')).not.toBeNull();
      TestBed.inject(Dialog).closeAll();
      tick();
      open(txn({ person_id: 1, person_name: 'Test Person One' }));
      expect(d().querySelector('.av')?.hasAttribute('data-person')).toBe(true);
    });

    it('shows a credit as plus with Cr, in Indian grouping', () => {
      open(txn({ direction: 'credit', amount_paise: 33_535_000 }));
      expect(flat(d().querySelector('.amount'))).toBe('+₹3,35,350.00 Cr');
    });

    it('falls back to the narration when the description is empty', () => {
      open(txn({ description: '', narration: 'TEST NARRATION ONLY' }));
      expect(flat(d().querySelector('.tx-head h3'))).toBe('TEST NARRATION ONLY');
    });

    it('is a dialog titled Transaction, with the row named under it', () => {
      open();
      const box = document.querySelector('[role="dialog"]')!;
      expect(box.getAttribute('aria-labelledby')).toBe('dialog-frame-title');
      expect(flat(document.getElementById('dialog-frame-title'))).toBe('Transaction');
    });

    it('shows the bank’s own columns: narration, reference, channel and balance', () => {
      open(txn({ ref_no: 'TESTREF1', channel: 'UPI', balance_paise: 123_456_789 }));
      expect(text()).toContain('UPI-TEST SHOP TWO-TESTSHOP@YBL');
      expect(text()).toContain('TESTREF1');
      expect(text()).toContain('UPI');
      expect(text()).toContain('₹12,34,567.89');
    });

    it('shows a dash for what the statement did not print', () => {
      open(txn({ ref_no: null, channel: null, balance_paise: null }));
      expect(fact('Reference')).toBe('—');
      expect(fact('Channel')).toBe('—');
      expect(fact('Balance after')).toBe('—');
    });

    it('copies the full narration', async () => {
      const writeText = vi.fn().mockResolvedValue(undefined);
      Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
      open(txn({ narration: 'UPI-TEST NARRATION' }));
      d().querySelector<HTMLButtonElement>('button[aria-label^="Copy narration"]')!.click();
      await Promise.resolve();
      tick();
      expect(writeText).toHaveBeenCalledWith('UPI-TEST NARRATION');
      expect(notice()).toBe('Narration copied.');
    });

    it('does not say the narration was copied when the clipboard refuses it', async () => {
      const writeText = vi.fn().mockRejectedValue(new Error('denied'));
      Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
      open(txn({ narration: 'UPI-TEST NARRATION' }));
      d().querySelector<HTMLButtonElement>('button[aria-label^="Copy narration"]')!.click();
      await Promise.resolve();
      tick();
      expect(notice()).toBe('Could not copy. Select the narration and copy it yourself.');
    });

    it('says so when the browser has no clipboard to write to', () => {
      Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true });
      open(txn({ narration: 'UPI-TEST NARRATION' }));
      d().querySelector<HTMLButtonElement>('button[aria-label^="Copy narration"]')!.click();
      tick();
      expect(notice()).toBe('Could not copy. Select the narration and copy it yourself.');
    });

    it('says each flag in words', () => {
      open(txn({ flags: ['balance-break', 'long-narration', 'header-text'] }));
      expect(text()).toContain('Balance break: the printed balance does not follow from the row before');
      expect(text()).toContain('Long narration');
      expect(text()).toContain('Header text');
    });

    it('explains a balance break with the printed balance and only the values the row has', () => {
      open(txn({ flags: ['balance-break'], direction: 'debit', amount_paise: 12345, balance_paise: 90000 }));
      const callout = d().querySelector('[data-test="balance-break"]')!;
      const said = callout.textContent!.replace(/\s+/g, ' ');
      expect(said).toContain('Printed balance after this row');
      expect(said).toContain('₹900.00');
      expect(said).toContain('less ₹123.45 (debit)');
      expect(said).toContain('cannot tell which one is off');
    });

    it('has no balance-break callout when the row has no such flag', () => {
      open(txn({ flags: ['long-narration'] }));
      expect(d().querySelector('[data-test="balance-break"]')).toBeNull();
    });

    it('says nothing about flags on a clean row', () => {
      open();
      expect(d().querySelector('.flag')).toBeNull();
    });

    it('closes with the Close button', () => {
      open();
      d().querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click();
      tick();
      expect(document.querySelector('app-tx-detail')).toBeNull();
    });
  });

  describe('category', () => {
    it('names a rule category by its label, without a lock', () => {
      open(txn({ category_key: 'food', category_source: 'rule' }));
      const block = flat(d().querySelector('[aria-labelledby="d-category"]'));
      expect(block).toContain('Food & Dining');
      expect(block).not.toContain('Set by you');
    });

    it('says a row has no category yet', () => {
      open();
      expect(flat(d().querySelector('[aria-labelledby="d-category"]'))).toContain('Untagged');
    });

    it('shows a lock and says so in words on a manual choice', () => {
      open(txn({ category_key: 'food', category_source: 'manual' }));
      const block = d().querySelector('[aria-labelledby="d-category"]')!;
      expect(flat(block)).toContain('Set by you');
      expect(block.querySelector('app-icon')).not.toBeNull();
    });

    it('offers only the Rent that fits the side of the row: paid on a debit, received on a credit', () => {
      const RENTS = [
        category({ key: 'rent', label: 'Rent', kind: 'expense' }),
        category({ key: 'rent_received', label: 'Rent', kind: 'income' }),
        category({ key: 'salary', label: 'Salary', kind: 'income' }),
      ];
      const choices = (row: Transaction) => {
        open(row);
        TestBed.inject(CategoriesService).categories.set(RENTS);
        tick();
        const options = [...categoryList().querySelectorAll('option')].map((o) => [o.value, o.textContent?.trim()]);
        TestBed.inject(Dialog).closeAll();
        return options;
      };
      expect(choices(txn({ direction: 'debit' }))).toEqual([
        ['', 'Untagged'],
        ['rent', 'Rent'],
        ['salary', 'Salary'],
      ]);
      expect(choices(txn({ direction: 'credit' }))).toEqual([
        ['', 'Untagged'],
        ['rent_received', 'Rent'],
        ['salary', 'Salary'],
      ]);
    });

    it('always shows the list, with Untagged chosen on a row with no category, and sends nothing', () => {
      open();
      expect(optionTexts(categoryList())).toEqual(['Untagged', 'Food & Dining', 'Refund']);
      expect(categoryList().value).toBe('');
      http.expectNone((r) => r.method === 'PATCH');
    });

    it('has the row’s category chosen, and no Change button', () => {
      open(txn({ category_key: 'refund', category_source: 'rule' }));
      expect(categoryList().value).toBe('refund');
      expect(optionTexts(categoryList())).toEqual(['Food & Dining', 'Refund']);
      expect(buttonIn(d(), 'Change')).toBeUndefined();
    });

    it('keeps a category that is not among the choices for the row, chosen', () => {
      open(txn({ category_key: 'gone', category_source: 'manual' }));
      expect(categoryList().value).toBe('gone');
    });

    describe('back to automatic', () => {
      const AUTOMATIC = '/api/transactions/1/category/automatic';

      it('is offered on a category the user chose, and not on one the rules gave', () => {
        open(txn({ category_key: 'food', category_source: 'manual' }));
        expect(button('Back to automatic')).toBeDefined();
        TestBed.inject(Dialog).closeAll();
        open(txn({ category_key: 'food', category_source: 'rule' }));
        expect(button('Back to automatic')).toBeUndefined();
      });

      it('is not offered on a row with no category', () => {
        open();
        expect(button('Back to automatic')).toBeUndefined();
      });

      it('asks for the rules’ category, shows it without the lock and says so', () => {
        open(txn({ category_key: 'refund', category_source: 'manual' }));
        button('Back to automatic')!.click();
        const req = http.expectOne(AUTOMATIC);
        expect(req.request.method).toBe('POST');
        req.flush(txn({ id: 1, category_key: 'food', category_source: 'rule' }));
        tick();
        expect(categoryList().value).toBe('food');
        expect(flat(d().querySelector('[aria-labelledby="d-category"]'))).not.toContain('Set by you');
        expect(button('Back to automatic')).toBeUndefined();
        expect(notice()).toContain('Back to automatic · category Food & Dining');
        expect(changed).toHaveBeenCalled();
      });

      it('says there is no category when the rules have none', () => {
        open(txn({ category_key: 'food', category_source: 'manual' }));
        button('Back to automatic')!.click();
        http.expectOne(AUTOMATIC).flush(txn({ id: 1, category_key: null, category_source: 'none' }));
        tick();
        expect(notice()).toContain('Back to automatic · no category');
        expect(categoryList().value).toBe('');
      });

      it('shows the reason and keeps the choice when it is refused', () => {
        open(txn({ category_key: 'food', category_source: 'manual' }));
        button('Back to automatic')!.click();
        http
          .expectOne(AUTOMATIC)
          .flush(
            { detail: { code: 'transaction_not_found', message: 'That transaction no longer exists.' } },
            { status: 404, statusText: 'Not Found' },
          );
        tick();
        expect(alert()).toContain('That transaction no longer exists.');
        expect(flat(d().querySelector('[aria-labelledby="d-category"]'))).toContain('Set by you');
      });

      it('closes an open offer for similar rows', () => {
        open(txn({ category_key: 'food', category_source: 'manual' }));
        button('Back to automatic')!.click();
        http.expectOne(AUTOMATIC).flush(txn({ id: 1, category_key: 'food', category_source: 'rule' }));
        tick();
        expect(panel()).toBeNull();
      });
    });

    function save(key: string) {
      choose(categoryList(), key);
    }

    function saved(key: string, similar = similarRows([])) {
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, category_key: key, category_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar?include_manual=true').flush(similar);
      tick();
    }

    const others = [
      txn({ id: 10, txn_date: '2026-02-01', narration: 'UPI-TEST SHOP TWO-TESTSHOP@YBL-1-A', category_key: 'refund', category_source: 'rule' }),
      txn({ id: 11, txn_date: '2026-01-15', narration: 'UPI-TESTSHOP PRIVATE-TESTSHOP@YBL-2-B', account_id: 2 }),
    ];

    it('saves the choice for that row only, marks it manual with a lock, and says so', () => {
      open();
      save('food');
      const patch = http.expectOne('/api/transactions/1');
      expect(patch.request.method).toBe('PATCH');
      expect(patch.request.body).toEqual({ category_key: 'food' });
      patch.flush(txn({ id: 1, category_key: 'food', category_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar?include_manual=true').flush(similarRows([]));
      tick();
      const block = flat(d().querySelector('[aria-labelledby="d-category"]'));
      expect(block).toContain('Food & Dining');
      expect(block).toContain('Set by you');
      expect(categoryList().value).toBe('food');
      expect(notice()).toContain('Saved · category Food & Dining');
    });

    it('puts the saved row in the list and tells the list something changed', () => {
      open();
      save('food');
      saved('food');
      expect(svc.items()[0].category_key).toBe('food');
      expect(changed).toHaveBeenCalled();
    });

    it('shows why a save failed and puts the list back on the row’s own category', () => {
      open();
      save('food');
      http
        .expectOne('/api/transactions/1')
        .flush(
          { detail: { code: 'unknown_category', message: "'food' is not a category in categories.yaml." } },
          { status: 400, statusText: 'Bad Request' },
        );
      tick();
      expect(alert()).toContain('is not a category');
      expect(categoryList().value).toBe('');
      expect(flat(d().querySelector('[aria-labelledby="d-category"]'))).toContain('Untagged');
      http.expectNone('/api/transactions/1/similar?include_manual=true');
      expect(changed).not.toHaveBeenCalled();
    });

    it('does not offer anything when no row looks like it', () => {
      open();
      save('food');
      saved('food', similarRows([], { count: 0 }));
      expect(panel()).toBeNull();
    });

    it('still says the row was saved when the similar rows could not be looked up', () => {
      open();
      save('food');
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, category_key: 'food', category_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar?include_manual=true').flush('down', { status: 500, statusText: 'Server Error' });
      tick();
      expect(notice()).toContain('Saved · category Food & Dining');
      expect(notice()).toContain('Could not look for similar rows');
      expect(panel()).toBeNull();
    });

    describe('similar rows', () => {
      beforeEach(() => {
        open();
        save('food');
        saved('food', similarRows(others));
      });

      it('asks, and lists every row before anything is sent', () => {
        expect(panel()?.textContent).toContain('Also apply Food & Dining to 2 similar rows?');
        expect(flat(panel())).toContain('the same VPA testshop@ybl');
        const items = [...panel()!.querySelectorAll('li')].map((li) => flat(li));
        expect(items.length).toBe(2);
        expect(items[0]).toContain('01 Feb 2026');
        expect(items[0]).toContain('UPI-TEST SHOP TWO-TESTSHOP@YBL-1-A');
        expect(items[0]).toContain('₹123.45');
        expect(items[0]).toContain('Refund');
        expect(items[1]).toContain('Untagged');
        expect(items[1]).toContain('Test Current');
        expect(checks().every((c) => c.checked)).toBe(true);
        http.expectNone((r) => r.url.endsWith('/similar/apply'));
      });

      it('sends exactly the confirmed rows and nothing else, then reloads the list quietly', () => {
        applyButton().click();
        const req = http.expectOne('/api/transactions/1/similar/apply');
        expect(req.request.body).toEqual({ category_key: 'food', transaction_ids: [10, 11] });
        req.flush({ changed: 2, previous: [] });
        tick();
        expect(panel()).toBeNull();
        expect(notice()).toContain('Set Food & Dining on 2 more rows.');
        expect(reload).toHaveBeenCalled();
      });

      it('leaves out a row the user unticks, and the button counts what is ticked', () => {
        checks()[0].click();
        tick();
        expect(applyButton().textContent).toContain('Apply to 1 row');
        applyButton().click();
        const req = http.expectOne('/api/transactions/1/similar/apply');
        expect(req.request.body).toEqual({ category_key: 'food', transaction_ids: [11] });
        req.flush({ changed: 1, previous: [] });
        tick();
        expect(notice()).toContain('Set Food & Dining on 1 more row.');
      });

      it('cannot apply with nothing ticked', () => {
        checks().forEach((c) => c.click());
        tick();
        expect(applyButton().disabled).toBe(true);
      });

      it('applies to none when the user says only this row, and the row itself stays saved', () => {
        buttonIn(panel()!, 'No, only this row')!.click();
        tick();
        expect(panel()).toBeNull();
        http.expectNone((r) => r.url.endsWith('/similar/apply'));
        expect(flat(d().querySelector('[aria-labelledby="d-category"]'))).toContain('Food & Dining');
      });

      it('shows the API’s reason, and the list again, when the rows changed meanwhile', () => {
        applyButton().click();
        http
          .expectOne('/api/transactions/1/similar/apply')
          .flush(
            { detail: { code: 'rows_changed', message: 'The similar rows changed since you looked. Check the list again.' } },
            { status: 409, statusText: 'Conflict' },
          );
        http.expectOne('/api/transactions/1/similar?include_manual=true').flush(similarRows([others[1]]));
        tick();
        expect(panel()?.textContent).toContain('The similar rows changed since you looked');
        expect(panel()?.textContent).toContain('Also apply Food & Dining to 1 similar row?');
        expect(checks().length).toBe(1);
        expect(reload).not.toHaveBeenCalled();
      });

      it('shows a plain reason for any other failure and keeps the list', () => {
        applyButton().click();
        http.expectOne('/api/transactions/1/similar/apply').flush('down', { status: 500, statusText: 'Server Error' });
        tick();
        expect(flat(panel()?.querySelector('[role="alert"]'))).toContain('did not work');
        expect(checks().length).toBe(2);
      });

      it('does not send twice while a request is out', () => {
        const apply = applyButton();
        apply.click();
        tick();
        expect(apply.disabled).toBe(true);
        apply.click();
        http.expectOne('/api/transactions/1/similar/apply').flush({ changed: 2, previous: [] });
      });

      describe('rows set by hand, and Undo', () => {
        const mine = txn({ id: 12, txn_date: '2026-01-10', narration: 'UPI-TEST SHOP TWO-TESTSHOP@YBL-3-C', category_key: 'food', category_source: 'manual' });
        const showing = (similar: Transaction[]) => {
          buttonIn(panel()!, 'No, only this row')!.click();
          tick();
          save('refund');
          saved('refund', similarRows(similar));
        };

        it('puts them apart in the list and leaves them out of the count in the question', () => {
          showing([others[0], mine]);
          expect(panel()?.textContent).toContain('Also apply Refund to 1 similar row?');
          expect(flat(panel()!.querySelector('h4'))).toBe('Set by you');
          expect(checks().map((x) => x.checked)).toEqual([true, false]);
        });

        it('does not offer a row the user already set to the category just chosen', () => {
          showing([{ ...mine, category_key: 'refund' }]);
          expect(panel()).toBeNull();
        });

        it('asks to change them when they are all that is left', () => {
          showing([mine, { ...mine, id: 13 }]);
          expect(panel()?.textContent).toContain('2 similar rows were set by you. Change them to Refund?');
        });

        it('sends a ticked one apart, and shows what was asked for as one list', () => {
          showing([others[0], mine]);
          checks()[1].click();
          tick();
          applyButton().click();
          const req = http.expectOne('/api/transactions/1/similar/apply');
          expect(req.request.body).toEqual({ category_key: 'refund', transaction_ids: [10], hand_set_ids: [12] });
          req.flush({ changed: 2, previous: [] });
        });

        const previous = [
          { id: 10, value: 'refund', source: 'rule' },
          { id: 11, value: null, source: 'none' },
        ];

        function applied() {
          applyButton().click();
          http.expectOne('/api/transactions/1/similar/apply').flush({ changed: 2, previous });
          tick();
        }

        it('offers Undo beside the line that says what was set', () => {
          applied();
          expect(notice()).toContain('Set Food & Dining on 2 more rows.');
          expect(buttonIn(d().querySelector('.stamp')!, 'Undo')).toBeDefined();
        });

        it('has no Undo when the answer says no row changed', () => {
          applyButton().click();
          http.expectOne('/api/transactions/1/similar/apply').flush({ changed: 0, previous: [] });
          tick();
          expect(buttonIn(d(), 'Undo')).toBeUndefined();
        });

        it('sends what was applied and what the rows held, then reloads the list and says so', () => {
          applied();
          reload.mockClear();
          buttonIn(d(), 'Undo')!.click();
          const req = http.expectOne('/api/transactions/similar/undo');
          expect(req.request.body).toEqual({ category_key: 'food', rows: previous });
          req.flush({ restored: 2 });
          tick();
          expect(notice()).toBe('Put 2 rows back.');
          expect(buttonIn(d(), 'Undo')).toBeUndefined();
          expect(reload).toHaveBeenCalled();
        });

        it('says how many rows had been changed since and stayed as they are', () => {
          applied();
          buttonIn(d(), 'Undo')!.click();
          http.expectOne('/api/transactions/similar/undo').flush({ restored: 1 });
          tick();
          expect(notice()).toBe('Put 1 row back; 1 changed since and stayed as they are.');
        });

        it('keeps Undo when it failed, and says so', () => {
          applied();
          buttonIn(d(), 'Undo')!.click();
          http.expectOne('/api/transactions/similar/undo').flush('down', { status: 500, statusText: 'Server Error' });
          tick();
          expect(notice()).toContain('Not undone.');
          expect(buttonIn(d(), 'Undo')).toBeDefined();
        });

        describe('when the details are replaced by a related payment', () => {
          const bar = () => TestBed.inject(Snackbar);
          const leave = () => {
            TestBed.inject(Dialog).closeAll();
            tick();
          };

          it('hands Undo to the snackbar with the same rows, and sends only those', () => {
            applied();
            leave();
            expect(bar().current()?.text).toBe('Set Food & Dining on 2 more rows.');
            reload.mockClear();
            bar().undo();
            const req = http.expectOne('/api/transactions/similar/undo');
            expect(req.request.body).toEqual({ category_key: 'food', rows: previous });
            req.flush({ restored: 1 });
            expect(bar().current()?.text).toBe('Put 1 row back; 1 changed since and stayed as they are.');
            expect(reload).toHaveBeenCalled();
          });

          it('says so when the undo fails, and sends nothing else', () => {
            applied();
            leave();
            bar().undo();
            http.expectOne('/api/transactions/similar/undo').flush('down', { status: 500, statusText: 'Server Error' });
            expect(bar().current()?.text).toContain('Not undone.');
          });

          it('has nothing to hand over once anything else was saved', () => {
            applied();
            save('refund');
            http.expectOne('/api/transactions/1').flush(txn({ id: 1, category_key: 'refund', category_source: 'manual' }));
            http.expectOne('/api/transactions/1/similar?include_manual=true').flush(similarRows([]));
            tick();
            bar().current.set(null);
            leave();
            expect(bar().current()).toBeNull();
          });

          it('hands nothing over once Undo was sent, so it cannot be sent twice', () => {
            applied();
            buttonIn(d(), 'Undo')!.click();
            const sent = http.expectOne('/api/transactions/similar/undo');
            leave();
            expect(bar().current()).toBeNull();
            sent.flush({ restored: 2 });
          });

          it('hands nothing over after a note was typed, which took the line away', () => {
            applied();
            type(noteBox(), 'Test note text');
            leave();
            http.expectOne('/api/transactions/1');
            expect(bar().current()?.undo).toBeUndefined();
          });

          it('says so when an apply answered after the details had gone is refused', () => {
            applyButton().click();
            leave();
            http
              .expectOne('/api/transactions/1/similar/apply')
              .flush({ detail: { code: 'rows_changed', message: 'Some rows changed.' } }, { status: 409, statusText: 'Conflict' });
            expect(bar().current()?.text).toBe('Not applied. Some rows changed.');
          });

          it('offers Undo for an apply that was answered after the details had gone', () => {
            applyButton().click();
            leave();
            http.expectOne('/api/transactions/1/similar/apply').flush({ changed: 2, previous });
            expect(bar().current()?.text).toBe('Set Food & Dining on 2 more rows.');
            bar().undo();
            http.expectOne('/api/transactions/similar/undo').flush({ restored: 2 });
            expect(bar().current()?.text).toBe('Put 2 rows back.');
          });
        });

        it('is gone once anything else is saved', () => {
          applied();
          save('refund');
          http.expectOne('/api/transactions/1').flush(txn({ id: 1, category_key: 'refund', category_source: 'manual' }));
          http.expectOne('/api/transactions/1/similar?include_manual=true').flush(similarRows([]));
          tick();
          expect(buttonIn(d(), 'Undo')).toBeUndefined();
        });
      });

      it('says when no similar rows are left after the rows changed', () => {
        applyButton().click();
        http
          .expectOne('/api/transactions/1/similar/apply')
          .flush({ detail: { code: 'rows_changed', message: 'Changed.' } }, { status: 409, statusText: 'Conflict' });
        http.expectOne('/api/transactions/1/similar?include_manual=true').flush(similarRows([], { count: 0 }));
        tick();
        expect(panel()).toBeNull();
        expect(notice()).toContain('No similar rows are left to change.');
      });
    });
  });

  describe('payee', () => {
    const payeeBlock = () => fact('Payee (found)');

    it('names the payee the app found, apart from the person', () => {
      open(txn({ payee_id: 5, payee_name: 'Test Payee One', person_id: 1, person_name: 'Test Person One' }));
      expect(payeeBlock()).toContain('Test Payee One');
      expect(payeeBlock()).not.toContain('Test Person One');
      expect(flat(d().querySelector('[aria-labelledby="d-person"]'))).toContain('Test Person One');
    });

    it('keeps the payee when the row has no person', () => {
      open(txn({ payee_id: 5, payee_name: 'Test Payee One' }));
      expect(payeeBlock()).toContain('Test Payee One');
      expect(personList().value).toBe('');
    });

    it('says when no payee was found', () => {
      open();
      expect(payeeBlock()).toContain('No payee found');
    });
  });

  describe('person suggestion', () => {
    const fit = (id: number, name: string, matched: PersonFit['matched'] = 'name', score = 50): PersonFit => ({
      person_id: id,
      name,
      matched,
      score,
      reasons:
        matched === 'name'
          ? [{ points: 50, text: `The name on this row is ${name}'s name.` }]
          : [{ points: score, text: `That name is on 1 row you gave to ${name}.` }],
    });
    const suggestion = () => d().querySelector<HTMLElement>('[aria-labelledby="d-suggestion"]');

    it('is not asked for a row that already has a person', () => {
      open(txn({ person_id: 1, person_name: 'Test Person One' }));
      http.expectNone((r) => r.url.startsWith('/api/people/row-suggestions'));
    });

    it('shows nothing when no person fits', () => {
      open(txn());
      expect(suggestion()).toBeNull();
    });

    it('is its own block under the fields, not inside the Person field', () => {
      open(txn(), PEOPLE, [fit(1, 'Test Person One')]);
      expect(suggestion()).not.toBeNull();
      expect(d().querySelector('.form')!.contains(suggestion())).toBe(false);
      expect(d().querySelector('[aria-labelledby="d-person"]')!.querySelector('.suggest')).toBeNull();
    });

    it('says the payee could be the person, marks it a suggestion and says why', () => {
      open(txn(), PEOPLE, [fit(1, 'Test Person One')]);
      expect(flat(suggestion()!.querySelector('h3'))).toBe('This payee could be Test Person One Suggestion');
      expect(flat(suggestion()!.querySelector('.reasons'))).toBe("+50The name on this row is Test Person One's name.");
      expect(buttonIn(suggestion()!, 'Set Test Person One')).toBeDefined();
      expect(buttonIn(suggestion()!, 'Someone else…')).toBeDefined();
      expect(flat(suggestion())).toContain('Sets this row only. To link every row of this payee, use People.');
    });

    it('shows the score out of 100 as a number and a bar, and the points of each reason', () => {
      open(txn(), PEOPLE, [fit(1, 'Test Person One', 'name', 64)]);
      expect(flat(suggestion()!.querySelector('.score'))).toBe('Score 64 of 100');
      expect(suggestion()!.querySelector<HTMLElement>('.meter i')!.style.width).toBe('64%');
      expect(suggestion()!.querySelector('.meter')!.getAttribute('aria-hidden')).toBe('true');
    });

    it('says Not a person, which chooses nobody for this row and takes the suggestion away', () => {
      open(txn(), PEOPLE, [fit(1, 'Test Person One')]);
      buttonIn(suggestion()!, 'Not a person')!.click();
      const patch = http.expectOne('/api/transactions/1');
      expect(patch.request.body).toEqual({ person_id: null });
      patch.flush(txn({ id: 1, person_id: null, person_name: null, person_source: 'manual' }));
      tick();
      expect(suggestion()).toBeNull();
      expect(notice()).toContain('Saved · no person');
    });

    it('lists every person when two share the name, with a Set button for each, and links nobody', () => {
      open(txn(), PEOPLE, [fit(1, 'Test Person One'), fit(2, 'Test Person Two', 'linked_row')]);
      expect(flat(suggestion()!.querySelector('h3'))).toBe('This payee could be one of these people Suggestion');
      const fits = [...suggestion()!.querySelectorAll('.fit')];
      expect(fits.map((f) => flat(f.querySelector('h4')))).toEqual(['Test Person One', 'Test Person Two']);
      expect(fits.map((f) => flat(f.querySelector('.score')))).toEqual(['Score 50 of 100', 'Score 50 of 100']);
      expect(flat(fits[1].querySelector('.reasons'))).toBe('+50That name is on 1 row you gave to Test Person Two.');
      expect(buttonIn(suggestion()!, 'Set Test Person One')).toBeDefined();
      expect(buttonIn(suggestion()!, 'Set Test Person Two')).toBeDefined();
      http.expectNone('/api/transactions/1');
    });

    it('sets the person on this row only when the button is pressed, and the suggestion goes', () => {
      open(txn(), PEOPLE, [fit(2, 'Test Person Two')]);
      buttonIn(suggestion()!, 'Set Test Person Two')!.click();
      const patch = http.expectOne('/api/transactions/1');
      expect(patch.request.body).toEqual({ person_id: 2 });
      patch.flush(txn({ id: 1, person_id: 2, person_name: 'Test Person Two' }));
      http.expectOne('/api/transactions/1/similar?for=person&include_manual=true').flush(similarRows([]));
      tick();
      expect(suggestion()).toBeNull();
      expect(flat(d().querySelector('[aria-labelledby="d-person"]'))).toContain('Test Person Two');
      expect(notice()).toContain('Saved · person Test Person Two');
    });

    it('keeps the suggestion and says why when the save is refused', () => {
      open(txn(), PEOPLE, [fit(2, 'Test Person Two')]);
      buttonIn(suggestion()!, 'Set Test Person Two')!.click();
      http
        .expectOne('/api/transactions/1')
        .flush({ detail: { code: 'unknown_person', message: 'That person does not exist.' } }, { status: 400, statusText: 'Bad Request' });
      tick();
      expect(suggestion()).not.toBeNull();
      expect(alert()).toContain('That person does not exist.');
    });

    it('sends the choice to the Person list on Someone else…, and saves nothing', () => {
      open(txn(), PEOPLE, [fit(2, 'Test Person Two')]);
      buttonIn(suggestion()!, 'Someone else…')!.click();
      tick();
      expect(document.activeElement).toBe(personList()!.nextElementSibling);
      http.expectNone('/api/transactions/1');
      expect(suggestion()).not.toBeNull();
    });

    it('shows no suggestion, and no error, when it cannot be read', () => {
      open(txn(), PEOPLE, 'fail');
      expect(suggestion()).toBeNull();
      expect(d().querySelector('[role="alert"]')).toBeNull();
    });
  });

  describe('who set the person', () => {
    it('says Person set by you when the row opens with a person the user chose', () => {
      open(txn({ person_id: 1, person_name: 'Test Person One', person_source: 'manual' }));
      expect(notice()).toBe('Person set by you');
    });

    it('says Person linked by you for a person a saved link gave', () => {
      open(txn({ person_id: 1, person_name: 'Test Person One', person_source: 'link' }));
      expect(notice()).toBe('Person linked by you');
    });

    it('says nothing for a row with no person, or whose person was chosen to be nobody', () => {
      open(txn());
      expect(notice()).toBe('');
    });

    it('gives way to what was just saved', () => {
      open(txn({ person_id: 1, person_name: 'Test Person One', person_source: 'manual' }));
      const list = d().querySelector<HTMLSelectElement>('[aria-labelledby="d-person"] select')!;
      list.value = '2';
      list.dispatchEvent(new Event('change'));
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, person_id: 2, person_name: 'Test Person Two', person_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar?for=person&include_manual=true').flush(similarRows([]));
      tick();
      expect(notice()).toBe('Saved · person Test Person Two');
    });
  });

  describe('person', () => {
    const personBlock = () => flat(d().querySelector('[aria-labelledby="d-person"]'));

    it('says a person is not a category and changes no total', () => {
      open();
      expect(personBlock()).toContain('It does not change any total.');
    });

    it('shows None chosen on a row with no person, and has no Set person or Clear person button', () => {
      open();
      expect(personList().value).toBe('');
      expect(optionTexts(personList())[0]).toBe('None');
      expect(button('Set person')).toBeUndefined();
      expect(button('Clear person')).toBeUndefined();
    });

    it('has the row’s person chosen in the list', () => {
      open(txn({ person_id: 1, person_name: 'Test Person One' }));
      expect(personList().value).toBe('1');
      expect(button('Change')).toBeUndefined();
    });

    it('keeps the row’s person chosen when the list of people has not loaded', () => {
      svc.items.set([txn({ person_id: 7, person_name: 'Test Person Seven' })]);
      TestBed.inject(Dialog).open(TxDetail, {
        data: { row: txn({ person_id: 7, person_name: 'Test Person Seven' }), changed, reload },
        injector: TestBed.inject(Injector),
      });
      http.expectOne('/api/people');
      tick();
      expect(personList().value).toBe('7');
    });

    it('lists None, the people by name and New person…, and sends nothing', () => {
      open();
      expect(optionTexts(personList())).toEqual(['None', 'Test Person One', 'Test Person Two', 'New person…']);
      http.expectNone((r) => r.method === 'PATCH');
    });

    it('shows a plain error with a retry when the people cannot be loaded', () => {
      svc.items.set([txn()]);
      TestBed.inject(Dialog).open(TxDetail, {
        data: { row: txn(), changed, reload },
        injector: TestBed.inject(Injector),
      });
      http.expectOne('/api/people').flush('down', { status: 500, statusText: 'Server Error' });
      http.expectOne('/api/people/row-suggestions/1').flush({ items: [] });
      tick();
      expect(alert()).toContain('Could not load the people');
      button('Retry')!.click();
      http.expectOne('/api/people').flush({ items: PEOPLE });
      tick();
      expect(optionTexts(personList())).toContain('Test Person One');
    });

    it('opens a box for a new name from New person…, leaving the list on the row’s person', () => {
      open(txn({ person_id: 1, person_name: 'Test Person One' }));
      expect(d().querySelector('#d-person-new')).toBeNull();
      choose(personList(), 'new');
      expect(d().querySelector('#d-person-new')).not.toBeNull();
      expect(personList().value).toBe('1');
      http.expectNone((r) => r.method === 'PATCH');
    });

    it('closes the box for a new name on Escape or Cancel, without sending anything or closing the dialog', () => {
      open();
      choose(personList(), 'new');
      d().querySelector('#d-person-new')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      tick();
      expect(d().querySelector('#d-person-new')).toBeNull();
      expect(document.querySelector('app-tx-detail')).not.toBeNull();
      choose(personList(), 'new');
      buttonIn(d(), 'Cancel')!.click();
      tick();
      expect(d().querySelector('#d-person-new')).toBeNull();
      http.expectNone((r) => r.method === 'PATCH');
    });

    function pick(id: string) {
      choose(personList(), id);
    }

    const rowWith = (id: number, name: string) => txn({ id: 1, person_id: id, person_name: name });

    it('saves the chosen person for that row only and says so, without touching the category', () => {
      open(txn({ category_key: 'food', category_source: 'rule' }));
      pick('2');
      const patch = http.expectOne('/api/transactions/1');
      expect(patch.request.method).toBe('PATCH');
      expect(patch.request.body).toEqual({ person_id: 2 });
      patch.flush({ ...rowWith(2, 'Test Person Two'), category_key: 'food', category_source: 'rule' });
      http.expectOne('/api/transactions/1/similar?for=person&include_manual=true').flush(similarRows([]));
      tick();
      expect(personBlock()).toContain('Test Person Two');
      expect(notice()).toContain('Saved · person Test Person Two');
      expect(flat(d().querySelector('[aria-labelledby="d-category"]'))).not.toContain('Set by you');
      expect(svc.items()[0].person_name).toBe('Test Person Two');
      expect(changed).toHaveBeenCalled();
    });

    it('shows why a save failed and puts the list back on None', () => {
      open();
      pick('2');
      http
        .expectOne('/api/transactions/1')
        .flush(
          { detail: { code: 'unknown_person', message: 'That person does not exist.' } },
          { status: 400, statusText: 'Bad Request' },
        );
      tick();
      expect(alert()).toContain('That person does not exist.');
      expect(personList().value).toBe('');
      http.expectNone('/api/transactions/1/similar?for=person&include_manual=true');
    });

    it('clears the person by choosing None, which is its own request and offers nothing', () => {
      open(rowWith(1, 'Test Person One'));
      choose(personList(), '');
      const patch = http.expectOne('/api/transactions/1');
      expect(patch.request.body).toEqual({ person_id: null });
      patch.flush(txn({ id: 1 }));
      tick();
      expect(personList().value).toBe('');
      expect(notice()).toContain('Saved · no person');
      expect(panel()).toBeNull();
    });

    it('adds a person by name, then gives the row that person', () => {
      open();
      choose(personList(), 'new');
      type(d().querySelector<HTMLInputElement>('#d-person-new')!, '  Test Person Three ');
      buttonIn(d(), 'Add and use')!.click();
      const add = http.expectOne('/api/people');
      expect(add.request.method).toBe('POST');
      expect(add.request.body).toEqual({ name: 'Test Person Three' });
      add.flush(person({ id: 3, name: 'Test Person Three' }), { status: 201, statusText: 'Created' });
      const patch = http.expectOne('/api/transactions/1');
      expect(patch.request.body).toEqual({ person_id: 3 });
      patch.flush(rowWith(3, 'Test Person Three'));
      http.expectOne('/api/transactions/1/similar?for=person&include_manual=true').flush(similarRows([]));
      tick();
      expect(personBlock()).toContain('Test Person Three');
      expect(TestBed.inject(PeopleService).people().map((p) => p.name)).toEqual([
        'Test Person One',
        'Test Person Three',
        'Test Person Two',
      ]);
    });

    it('uses the person already there when the name exists in another case', () => {
      open();
      choose(personList(), 'new');
      type(d().querySelector<HTMLInputElement>('#d-person-new')!, 'test person one');
      buttonIn(d(), 'Add and use')!.click();
      http.expectOne('/api/people').flush(person({ id: 1, name: 'Test Person One' }), { status: 200, statusText: 'OK' });
      const patch = http.expectOne('/api/transactions/1');
      expect(patch.request.body).toEqual({ person_id: 1 });
      patch.flush(rowWith(1, 'Test Person One'));
      http.expectOne('/api/transactions/1/similar?for=person&include_manual=true').flush(similarRows([]));
      tick();
      expect(TestBed.inject(PeopleService).people().length).toBe(2); // not added twice
    });

    it('cannot add a blank name', () => {
      open();
      choose(personList(), 'new');
      type(d().querySelector<HTMLInputElement>('#d-person-new')!, '   ');
      expect(buttonIn(d(), 'Add and use')!.disabled).toBe(true);
    });

    it('shows the API’s reason when a name is refused, and does not touch the row', () => {
      open();
      choose(personList(), 'new');
      type(d().querySelector<HTMLInputElement>('#d-person-new')!, 'Test Person Three');
      buttonIn(d(), 'Add and use')!.click();
      http
        .expectOne('/api/people')
        .flush(
          { detail: { code: 'bad_name', message: 'A person needs a name of 1 to 100 characters.' } },
          { status: 400, statusText: 'Bad Request' },
        );
      tick();
      expect(alert()).toContain('A person needs a name');
      http.expectNone((r) => r.method === 'PATCH');
    });

    describe('similar rows', () => {
      const others = [
        txn({ id: 10, txn_date: '2026-02-01', narration: 'UPI-TEST SHOP TWO-TESTSHOP@YBL-1-A', person_id: 2, person_name: 'Test Person Two' }),
        txn({ id: 11, txn_date: '2026-01-15', narration: 'UPI-TESTSHOP PRIVATE-TESTSHOP@YBL-2-B', account_id: 2 }),
      ];

      beforeEach(() => {
        open();
        pick('1');
        http.expectOne('/api/transactions/1').flush(rowWith(1, 'Test Person One'));
        http.expectOne('/api/transactions/1/similar?for=person&include_manual=true').flush(similarRows(others));
        tick();
      });

      it('asks for the person, and shows who each row has now', () => {
        expect(panel()?.textContent).toContain('Also apply Test Person One to 2 similar rows?');
        const items = [...panel()!.querySelectorAll('li')].map((li) => flat(li));
        expect(items[0]).toContain('Now: Test Person Two');
        expect(items[1]).toContain('Now: No person');
        expect(checks().every((c) => c.checked)).toBe(true);
      });

      it('sends exactly the ticked rows as a person, not a category', () => {
        checks()[0].click();
        tick();
        applyButton().click();
        const req = http.expectOne('/api/transactions/1/similar/apply');
        expect(req.request.body).toEqual({ person_id: 1, transaction_ids: [11] });
        req.flush({ changed: 1, previous: [] });
        tick();
        expect(panel()).toBeNull();
        expect(notice()).toContain('Set Test Person One on 1 more row.');
        expect(reload).toHaveBeenCalled();
      });

      it('shows the API’s reason and the list again when the rows changed meanwhile', () => {
        applyButton().click();
        http
          .expectOne('/api/transactions/1/similar/apply')
          .flush(
            { detail: { code: 'rows_changed', message: 'The similar rows changed since you looked. Check the list again.' } },
            { status: 409, statusText: 'Conflict' },
          );
        http.expectOne('/api/transactions/1/similar?for=person&include_manual=true').flush(similarRows([others[1]]));
        tick();
        expect(panel()?.textContent).toContain('The similar rows changed since you looked');
        expect(checks().length).toBe(1);
      });

      it('applies to none when the user says only this row', () => {
        buttonIn(panel()!, 'No, only this row')!.click();
        tick();
        expect(panel()).toBeNull();
        http.expectNone((r) => r.url.endsWith('/similar/apply'));
      });

      it('can be taken back, as a person', () => {
        applyButton().click();
        const previous = [{ id: 10, value: 2, source: 'manual' }];
        http.expectOne('/api/transactions/1/similar/apply').flush({ changed: 1, previous });
        tick();
        buttonIn(d(), 'Undo')!.click();
        const req = http.expectOne('/api/transactions/similar/undo');
        expect(req.request.body).toEqual({ person_id: 1, rows: previous });
        req.flush({ restored: 1 });
        tick();
        expect(notice()).toBe('Put 1 row back.');
      });
    });
  });

  describe('note', () => {
    beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }));
    afterEach(() => vi.useRealTimers());

    it('starts empty with a counter, and cannot save nothing', () => {
      open();
      expect(noteBox().value).toBe('');
      expect(text()).toContain('0 / 500');
      expect(button('Save note')).toBeUndefined();
      expect(button('Clear note')).toBeUndefined();
    });

    it('shows the note a row has', () => {
      open(txn({ note: 'Test note text' }));
      expect(noteBox().value).toBe('Test note text');
      expect(text()).toContain('14 / 500');
      expect(button('Clear note')).toBeDefined();
      expect(button('Save note')).toBeUndefined();
    });

    it('counts what is typed and stops at 500 characters', () => {
      open();
      type(noteBox(), 'abc');
      expect(text()).toContain('3 / 500');
      expect(noteBox().getAttribute('maxlength')).toBe('500');
      TestBed.inject(Dialog).closeAll(); // closing sends what was typed
      tick();
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, note: 'abc' }));
    });

    it('saves the trimmed note for that row, and says so', () => {
      open();
      type(noteBox(), '  Test note text  ');
      pause();
      const patch = http.expectOne('/api/transactions/1');
      expect(patch.request.method).toBe('PATCH');
      expect(patch.request.body).toEqual({ note: 'Test note text' });
      patch.flush(txn({ id: 1, note: 'Test note text' }));
      tick();
      expect(notice()).toBe('Saved · note');
      expect(noteBox().value).toBe('Test note text');
      expect(svc.items()[0].note).toBe('Test note text');
      expect(changed).toHaveBeenCalled();
    });

    it('clears a note with null', () => {
      open(txn({ note: 'Test note text' }));
      button('Clear note')!.click();
      const patch = http.expectOne('/api/transactions/1');
      expect(patch.request.body).toEqual({ note: null });
      patch.flush(txn({ id: 1 }));
      tick();
      expect(notice()).toBe('Saved · note cleared');
      expect(noteBox().value).toBe('');
      expect(button('Clear note')).toBeUndefined();
    });

    it('clears a note by saving a blank one', () => {
      open(txn({ note: 'Test note text' }));
      type(noteBox(), '   ');
      pause();
      expect(http.expectOne('/api/transactions/1').request.body).toEqual({ note: null });
    });

    it('shows the API’s reason when the note is refused and keeps what was typed', () => {
      open();
      type(noteBox(), 'Test note text');
      pause();
      http
        .expectOne('/api/transactions/1')
        .flush(
          { detail: { code: 'note_too_long', message: 'A note can have at most 500 characters.' } },
          { status: 400, statusText: 'Bad Request' },
        );
      tick();
      expect(alert()).toContain('at most 500 characters');
      expect(noteBox().value).toBe('Test note text');
      expect(changed).not.toHaveBeenCalled();
    });

    it('sends once for one pause, and not again until something more is typed', () => {
      open();
      type(noteBox(), 'Test note text');
      pause();
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, note: 'Test note text' }));
      tick();
      vi.advanceTimersByTime(5_000);
      http.expectNone('/api/transactions/1');
    });

    it('has no Save note button: the note saves itself', () => {
      open();
      type(noteBox(), 'Test note text');
      expect(button('Save note')).toBeUndefined();
      pause();
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, note: 'Test note text' }));
    });
  });

  describe('transfer', () => {
    const confirmed = () => link({ id: 7, status: 'confirmed', source: 'manual', score: null, reasons: [] });
    const transferBlock = () => flat(d().querySelector('[aria-labelledby="d-transfer"]'));
    const categoryBlock = () => d().querySelector<HTMLElement>('[aria-labelledby="d-category"]')!;
    const xferBox = () => d().querySelector<HTMLElement>('[aria-labelledby="d-xfer-suggestion"]');

    it('says a row is in no transfer, and offers Link to my account', () => {
      open();
      expect(transferBlock()).toContain('Not in a transfer.');
      expect(button('Link to my account')!.getAttribute('aria-label')).toBe('Link the 05 Mar 2026 row to my account');
    });

    it('puts "Transfer · left out of totals" where the category list was, for a confirmed transfer', () => {
      open(txn({ transfer_link_id: 5, transfer_status: 'confirmed' }));
      expect(flat(categoryBlock())).toBe('CategoryTransfer · left out of totals');
      expect(categoryBlock().querySelector('select')).toBeNull();
      expect(d().querySelector('[aria-labelledby="d-transfer"]')).toBeNull();
      expect(button('Link to my account')).toBeUndefined();
    });

    it('keeps the category list for a suggested transfer, which still counts in the totals', () => {
      open(txn({ transfer_link_id: 5, transfer_status: 'suggested', transfer_score: 80 }));
      expect(categoryBlock().querySelector('select')).not.toBeNull();
      expect(d().querySelector('[aria-labelledby="d-transfer"]')).toBeNull();
    });

    it('says a suggested transfer may be to your own account, with its score, and that it still counts', () => {
      open(txn({ transfer_link_id: 5, transfer_status: 'suggested', transfer_score: 80 }));
      expect(flat(xferBox()!.querySelector('h3'))).toBe('This may be a transfer to your own account Score 80 of 100');
      expect(flat(xferBox())).toContain('Counted in spends and income until you decide.');
      const a = xferBox()!.querySelector('a')!;
      expect(a.textContent?.trim()).toBe('Review in Transfers');
      expect(a.getAttribute('href')).toBe('/transfers?status=suggested');
    });

    it('shows no score when the link has none, and no box for a row in no transfer or a confirmed one', () => {
      open(txn({ transfer_link_id: 5, transfer_status: 'suggested', transfer_score: null }));
      expect(flat(xferBox()!.querySelector('h3'))).toBe('This may be a transfer to your own account');
      TestBed.inject(Dialog).closeAll();
      tick();
      open();
      expect(xferBox()).toBeNull();
      TestBed.inject(Dialog).closeAll();
      tick();
      open(txn({ transfer_link_id: 5, transfer_status: 'confirmed' }));
      expect(xferBox()).toBeNull();
    });

    it('leaves the dialog when Review in Transfers is chosen', () => {
      open(txn({ transfer_link_id: 5, transfer_status: 'suggested', transfer_score: 80 }));
      xferBox()!.querySelector<HTMLAnchorElement>('a')!.click();
      tick();
      expect(document.querySelector('app-tx-detail')).toBeNull();
    });

    function linkToDeposit() {
      TestBed.inject(AccountsService).accounts.update((l) => [...l, account({ id: 3, kind: 'deposit', bank: 'SBI', name: 'Test Deposit' })]);
      button('Link to my account')!.click();
      tick();
      choose(d().querySelector<HTMLSelectElement>('#link-account')!, '3');
      buttonIn(d(), 'Link')!.click();
    }

    it('opens the link panel and sends nothing yet', () => {
      open();
      button('Link to my account')!.click();
      tick();
      expect(d().querySelector('app-link-panel')).not.toBeNull();
      expect(button('Link to my account')).toBeUndefined();
      http.expectNone('/api/transfers');
    });

    it('closes the panel on Cancel and offers the button again', () => {
      open();
      button('Link to my account')!.click();
      tick();
      buttonIn(d(), 'Cancel')!.click();
      tick();
      expect(d().querySelector('app-link-panel')).toBeNull();
      expect(button('Link to my account')).toBeDefined();
    });

    it('links the row to the account, marks it confirmed in the list, and says so', () => {
      open();
      linkToDeposit();
      const req = http.expectOne('/api/transfers');
      expect(req.request.body).toEqual({ transaction_id: 1, account_id: 3 });
      req.flush(confirmed(), { status: 201, statusText: 'Created' });
      tick();
      expect(d().querySelector('app-link-panel')).toBeNull();
      expect(flat(categoryBlock())).toBe('CategoryTransfer · left out of totals');
      expect(button('Link to my account')).toBeUndefined();
      expect(button('Undo')).toBeDefined();
      expect(notice()).toContain('Linked the 05 Mar 2026 row to Test Deposit.');
      expect(notice()).toContain('left out of spending and income totals');
      expect(svc.items()[0].transfer_status).toBe('confirmed');
      expect(changed).toHaveBeenCalled();
    });

    it('marks both rows when both are in the list, and one undo clears both', () => {
      const mate = txn({ id: 20, account_id: 2, direction: 'credit', txn_date: '2026-03-06' });
      open();
      svc.items.set([txn(), mate]);
      button('Link to my account')!.click();
      tick();
      d().querySelector<HTMLInputElement>('input[name="link-mode"][value="row"]')!.click();
      http.expectOne('/api/transactions/1/link-candidates').flush({ count: 1, items: [mate] });
      tick();
      d().querySelector<HTMLInputElement>('input[name="link-row"]')!.click();
      tick();
      buttonIn(d(), 'Link')!.click();
      const req = http.expectOne('/api/transfers');
      expect(req.request.body).toEqual({ transaction_id: 1, other_transaction_id: 20 });
      req.flush(confirmed());
      tick();
      expect(svc.items().map((t) => t.transfer_status)).toEqual(['confirmed', 'confirmed']);
      expect(notice()).toContain('Linked the 05 Mar 2026 row to the 06 Mar 2026 row in Test Current.');
      button('Undo')!.click();
      http.expectOne('/api/transfers/7/unlink').flush({ link: null });
      tick();
      expect(svc.items().map((t) => t.transfer_status)).toEqual([null, null]);
    });

    it('undoes the link, which removes it, clears the mark, and offers the link again', () => {
      open();
      linkToDeposit();
      http.expectOne('/api/transfers').flush(confirmed());
      tick();
      button('Undo')!.click();
      const req = http.expectOne('/api/transfers/7/unlink');
      expect(req.request.method).toBe('POST');
      req.flush({ link: null });
      tick();
      expect(transferBlock()).toContain('Not in a transfer.');
      expect(button('Link to my account')).toBeDefined();
      expect(button('Undo')).toBeUndefined();
      expect(notice()).toContain('Link removed.');
    });

    it('says so, and asks the list to reload, when the undo is refused', () => {
      open();
      linkToDeposit();
      http.expectOne('/api/transfers').flush(confirmed());
      tick();
      button('Undo')!.click();
      http
        .expectOne('/api/transfers/7/unlink')
        .flush(
          { detail: { code: 'transfer_not_found', message: 'That transfer no longer exists.' } },
          { status: 404, statusText: 'Not Found' },
        );
      tick();
      expect(alert()).toContain('That transfer no longer exists.');
      expect(reload).toHaveBeenCalled();
    });

    it('asks the list to reload when a row was linked meanwhile, and keeps the panel with the reason', () => {
      open();
      linkToDeposit();
      http
        .expectOne('/api/transfers')
        .flush(
          { detail: { code: 'already_linked', message: 'That row already has a suggested transfer. Confirm or reject it first.' } },
          { status: 409, statusText: 'Conflict' },
        );
      tick();
      expect(d().querySelector('app-link-panel [role="alert"]')?.textContent).toContain('already has a suggested transfer');
      expect(reload).toHaveBeenCalled();
    });
  });

  describe('the row follows the list', () => {
    it('shows the row as the list holds it after a reload', () => {
      open(txn({ category_key: null }));
      svc.items.set([txn({ category_key: 'food', category_source: 'rule' })]);
      tick();
      expect(flat(d().querySelector('[aria-labelledby="d-category"]'))).toContain('Food & Dining');
    });

    it('keeps the row when a reload leaves it out of the list', () => {
      open(txn({ description: 'Test Shop Two' }));
      svc.items.set([]);
      tick();
      expect(flat(d().querySelector('.tx-head h3'))).toBe('Test Shop Two');
    });
  });

  describe('saving as you go', () => {
    const unauthorized = { status: 401, statusText: 'Unauthorized' };

    beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }));
    afterEach(() => vi.useRealTimers());

    it('saves the note by itself after a pause in typing, and says Saved', () => {
      open();
      type(noteBox(), 'Test note text');
      vi.advanceTimersByTime(799);
      http.expectNone('/api/transactions/1');
      vi.advanceTimersByTime(1);
      const req = http.expectOne('/api/transactions/1');
      expect(req.request.body).toEqual({ note: 'Test note text' });
      req.flush(txn({ id: 1, note: 'Test note text' }));
      tick();
      expect(notice()).toContain('Saved · note');
      expect(d().querySelectorAll('.saved').length).toBe(0);
    });

    it('waits again while typing goes on, and sends the last text once', () => {
      open();
      type(noteBox(), 'Test');
      vi.advanceTimersByTime(500);
      type(noteBox(), 'Test note');
      vi.advanceTimersByTime(500);
      http.expectNone('/api/transactions/1');
      vi.advanceTimersByTime(300);
      const req = http.expectOne('/api/transactions/1');
      expect(req.request.body).toEqual({ note: 'Test note' });
      req.flush(txn({ id: 1, note: 'Test note' }));
    });

    it('does not send a note again by itself after a refusal, only on Retry, once', () => {
      open();
      type(noteBox(), 'Test note text');
      vi.advanceTimersByTime(800);
      http.expectOne('/api/transactions/1').flush({ detail: 'Log in first.' }, unauthorized);
      tick();
      expect(alert()).toContain('Not saved');
      expect(notice()).toBe('');
      vi.advanceTimersByTime(60_000);
      http.expectNone('/api/transactions/1');
      buttonIn(d(), 'Retry')!.click();
      tick();
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, note: 'Test note text' }));
      vi.advanceTimersByTime(60_000);
      http.expectNone('/api/transactions/1');
    });

    it('sends what was typed if the dialog is closed within the pause', () => {
      open();
      type(noteBox(), 'Test note text');
      TestBed.inject(Dialog).closeAll();
      tick();
      const req = http.expectOne('/api/transactions/1');
      expect(req.request.body).toEqual({ note: 'Test note text' });
      req.flush(txn({ id: 1, note: 'Test note text' }));
      vi.advanceTimersByTime(5_000);
      http.expectNone('/api/transactions/1');
    });

    describe('typing while an earlier save is still on its way', () => {
      const first = () => {
        open();
        type(noteBox(), 'Test');
        pause();
        return http.expectOne('/api/transactions/1');
      };

      it('keeps the newer text when the answer arrives, and sends it after the answer', () => {
        const slow = first();
        type(noteBox(), 'Test note');
        slow.flush(txn({ id: 1, note: 'Test' }));
        tick();
        expect(noteBox().value).toBe('Test note');
        pause();
        const req = http.expectOne('/api/transactions/1');
        expect(req.request.body).toEqual({ note: 'Test note' });
        req.flush(txn({ id: 1, note: 'Test note' }));
      });

      it('still sends it when the pause ends before the answer', () => {
        const slow = first();
        type(noteBox(), 'Test note');
        pause();
        http.expectNone('/api/transactions/1');
        slow.flush(txn({ id: 1, note: 'Test' }));
        const req = http.expectOne('/api/transactions/1');
        expect(req.request.body).toEqual({ note: 'Test note' });
        req.flush(txn({ id: 1, note: 'Test note' }));
      });

      it('offers Retry for the newer text, not the older, when the earlier save is refused', () => {
        const slow = first();
        type(noteBox(), 'Test note');
        pause();
        slow.flush({ detail: 'Log in first.' }, unauthorized);
        tick();
        http.expectNone('/api/transactions/1');
        buttonIn(d(), 'Retry')!.click();
        tick();
        const req = http.expectOne('/api/transactions/1');
        expect(req.request.body).toEqual({ note: 'Test note' });
        req.flush(txn({ id: 1, note: 'Test note' }));
      });

      it('sends it when the details go away in between, and says so if that is refused', () => {
        const slow = first();
        type(noteBox(), 'Test note');
        TestBed.inject(Dialog).closeAll();
        tick();
        http.expectNone('/api/transactions/1');
        slow.flush(txn({ id: 1, note: 'Test' }));
        const req = http.expectOne('/api/transactions/1');
        expect(req.request.body).toEqual({ note: 'Test note' });
        req.error(new ProgressEvent('error'));
        expect(TestBed.inject(Snackbar).current()?.text).toBe(
          'Your last note was not saved. Could not reach the local API. Check that it is running, then try again.',
        );
      });
    });

    it('sends nothing when the dialog is closed with nothing typed', () => {
      open();
      TestBed.inject(Dialog).closeAll();
      tick();
      http.expectNone((r) => r.method === 'PATCH');
    });

    it('tells the user by a snackbar when the note sent on closing is refused for want of a session', () => {
      open();
      type(noteBox(), 'Test note text');
      TestBed.inject(Dialog).closeAll();
      tick();
      http.expectOne('/api/transactions/1').flush({ detail: 'Log in first.' }, unauthorized);
      expect(TestBed.inject(Snackbar).current()?.text).toBe(
        'Your last note was not saved because you were logged out. Open the row and type it again.',
      );
      http.expectNone('/api/transactions/1');
    });

    it('gives the reason by a snackbar when the note sent on closing is refused for another reason', () => {
      open();
      type(noteBox(), 'Test note text');
      TestBed.inject(Dialog).closeAll();
      tick();
      http
        .expectOne('/api/transactions/1')
        .flush(
          { detail: { code: 'note_too_long', message: 'A note can have at most 500 characters.' } },
          { status: 400, statusText: 'Bad Request' },
        );
      expect(TestBed.inject(Snackbar).current()?.text).toBe(
        'Your last note was not saved. A note can have at most 500 characters.',
      );
    });

    it('says nothing by snackbar when the note sent on closing is saved', () => {
      open();
      type(noteBox(), 'Test note text');
      TestBed.inject(Dialog).closeAll();
      tick();
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, note: 'Test note text' }));
      expect(TestBed.inject(Snackbar).current()).toBeNull();
    });

    it('does not use the snackbar for a refusal while the dialog is open', () => {
      open();
      type(noteBox(), 'Test note text');
      pause();
      http.expectOne('/api/transactions/1').flush({ detail: 'Log in first.' }, unauthorized);
      tick();
      expect(TestBed.inject(Snackbar).current()).toBeNull();
    });

    it('says what was saved in one line under the fields, and takes it away when something else is typed', () => {
      open();
      choose(categoryList(), 'refund');
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, category_key: 'refund', category_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar?include_manual=true').flush(similarRows([]));
      tick();
      expect(notice()).toBe('Saved · category Refund');
      expect(d().querySelectorAll('.saved').length).toBe(0);
      expect(d().querySelector('.form .stamp')!.getAttribute('aria-live')).toBe('polite');
      type(noteBox(), 'Test');
      expect(notice()).toBe('');
      vi.advanceTimersByTime(800);
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, note: 'Test' }));
    });

    it('says what was saved for the person too', () => {
      open();
      choose(personList(), '1');
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, person_id: 1, person_name: 'Test Person One' }));
      http.expectOne('/api/transactions/1/similar?for=person&include_manual=true').flush(similarRows([]));
      tick();
      expect(notice()).toBe('Saved · person Test Person One');
    });

    it('says Saving… while a save is on its way, and drops it when the save is refused', () => {
      open();
      choose(categoryList(), 'refund');
      expect(notice()).toBe('Saving…');
      http
        .expectOne('/api/transactions/1')
        .flush({ detail: { code: 'unknown_category', message: 'That category does not exist.' } }, { status: 400, statusText: 'Bad Request' });
      tick();
      expect(notice()).toBe('');
      expect(alert()).toContain('That category does not exist.');
    });
  });

  describe('when the session ended under a save', () => {
    beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }));
    afterEach(() => vi.useRealTimers());

    const unauthorized = { status: 401, statusText: 'Unauthorized' };
    const refuse = (url: string) => {
      http.expectOne(url).flush({ detail: 'Log in first.' }, unauthorized);
      tick();
    };

    it('keeps the typed note, says Not saved with a Retry, and sends nothing by itself', () => {
      open();
      type(noteBox(), 'Test note text');
      pause();
      refuse('/api/transactions/1');
      expect(alert()).toContain('Not saved');
      expect(buttonIn(d(), 'Retry')).toBeDefined();
      expect(noteBox().value).toBe('Test note text');
      expect(changed).not.toHaveBeenCalled();
      http.expectNone('/api/transactions/1');
    });

    it('sends the note once more on Retry, and only once', () => {
      open();
      type(noteBox(), 'Test note text');
      pause();
      refuse('/api/transactions/1');
      buttonIn(d(), 'Retry')!.click();
      tick();
      const again = http.expectOne('/api/transactions/1');
      expect(again.request.method).toBe('PATCH');
      expect(again.request.body).toEqual({ note: 'Test note text' });
      expect(buttonIn(d(), 'Retry')).toBeUndefined();
      again.flush(txn({ id: 1, note: 'Test note text' }));
      tick();
      expect(notice()).toContain('Saved · note');
      expect(d().querySelector('[role="alert"]')).toBeNull();
    });

    it('offers Retry again when the second try is also refused', () => {
      open();
      type(noteBox(), 'Test note text');
      pause();
      refuse('/api/transactions/1');
      buttonIn(d(), 'Retry')!.click();
      tick();
      refuse('/api/transactions/1');
      expect(alert()).toContain('Not saved');
      expect(buttonIn(d(), 'Retry')).toBeDefined();
    });

    it('offers no Retry for a refusal that has a reason of its own', () => {
      open();
      type(noteBox(), 'Test note text');
      pause();
      http
        .expectOne('/api/transactions/1')
        .flush(
          { detail: { code: 'note_too_long', message: 'A note can have at most 500 characters.' } },
          { status: 400, statusText: 'Bad Request' },
        );
      tick();
      expect(buttonIn(d(), 'Retry')).toBeUndefined();
    });

    it('retries a category with the same choice, once', () => {
      open();
      choose(categoryList(), 'food');
      refuse('/api/transactions/1');
      expect(flat(d().querySelector('[aria-labelledby="d-category"]'))).toContain('Not saved');
      expect(categoryList().value).toBe('food');
      buttonIn(d(), 'Retry')!.click();
      tick();
      const again = http.expectOne('/api/transactions/1');
      expect(again.request.body).toEqual({ category_key: 'food' });
      again.flush(txn({ id: 1, category_key: 'food', category_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar?include_manual=true').flush(similarRows([]));
      tick();
      expect(flat(d().querySelector('[aria-labelledby="d-category"]'))).toContain('Set by you');
    });

    it('retries a person with the same choice, once', () => {
      open();
      choose(personList(), '2');
      refuse('/api/transactions/1');
      expect(flat(d().querySelector('[aria-labelledby="d-person"]'))).toContain('Not saved');
      buttonIn(d(), 'Retry')!.click();
      tick();
      const again = http.expectOne('/api/transactions/1');
      expect(again.request.body).toEqual({ person_id: 2 });
      again.flush(txn({ id: 1, person_id: 2, person_name: 'Test Person Two' }));
      http.expectOne('/api/transactions/1/similar?for=person&include_manual=true').flush(similarRows([]));
    });

    it('retries applying to the ticked similar rows, sending exactly those, once', () => {
      const others = [
        txn({ id: 10, txn_date: '2026-02-01', narration: 'UPI-TEST SHOP TWO-TESTSHOP@YBL-1-A' }),
        txn({ id: 11, txn_date: '2026-01-15', narration: 'UPI-TESTSHOP PRIVATE-TESTSHOP@YBL-2-B', account_id: 2 }),
      ];
      open();
      choose(categoryList(), 'food');
      http.expectOne('/api/transactions/1').flush(txn({ id: 1, category_key: 'food', category_source: 'manual' }));
      http.expectOne('/api/transactions/1/similar?include_manual=true').flush(similarRows(others));
      tick();
      checks()[0].click();
      tick();
      applyButton().click();
      refuse('/api/transactions/1/similar/apply');
      expect(flat(panel()!.querySelector('[role="alert"]'))).toContain('Not saved');
      expect(checks().length).toBe(2);
      expect(checks()[0].checked).toBe(false);
      [...panel()!.querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Retry')!.click();
      tick();
      const again = http.expectOne('/api/transactions/1/similar/apply');
      expect(again.request.body).toEqual({ category_key: 'food', transaction_ids: [11] });
      again.flush({ changed: 1, previous: [] });
      tick();
      expect(panel()).toBeNull();
      expect(reload).toHaveBeenCalled();
    });

    it('retries removing a link, once', () => {
      open();
      TestBed.inject(AccountsService).accounts.update((l) => [...l, account({ id: 3, kind: 'deposit', bank: 'SBI', name: 'Test Deposit' })]);
      button('Link to my account')!.click();
      tick();
      choose(d().querySelector<HTMLSelectElement>('#link-account')!, '3');
      buttonIn(d(), 'Link')!.click();
      http.expectOne('/api/transfers').flush(link({ id: 7, status: 'confirmed', source: 'manual', score: null, reasons: [] }));
      tick();
      button('Undo')!.click();
      refuse('/api/transfers/7/unlink');
      expect(alert()).toContain('Not saved');
      buttonIn(d(), 'Retry')!.click();
      tick();
      http.expectOne('/api/transfers/7/unlink').flush(null);
      tick();
      expect(notice()).toContain('Link removed.');
    });
  });
});
