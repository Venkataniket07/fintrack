import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Injector } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { Transaction } from '../../models/transaction';
import { account } from '../../testing/account-fixture';
import { buttonIn, choose, flat, tick } from '../../testing/dialog-helpers';
import { FRAME_CONFIG } from '../dialog-frame';
import { person, similarRows, txn } from '../../testing/transaction-fixture';
import { TransactionsService } from '../../transactions.service';
import { TxDetail } from './tx-detail';

const HERE = txn({ id: 10, payee_id: 5, payee_name: 'Test Payee One', txn_date: '2026-03-05' });
const past = (id: number, over: Partial<Transaction> = {}) =>
  txn({
    id,
    payee_id: 5,
    payee_name: 'Test Payee One',
    txn_date: `2026-02-${String(30 - id).padStart(2, '0')}`,
    ...over,
  });

describe('TxDetail past payments', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  const section = () => document.querySelector('app-tx-history') as HTMLElement | null;
  const all = () => document.querySelector('app-tx-history-all') as HTMLElement | null;
  const rows = (scope: ParentNode) => [...scope.querySelectorAll('.past-row')].map((r) => flat(r));

  function open(row: Transaction = HERE, people = [] as ReturnType<typeof person>[]) {
    TestBed.inject(TransactionsService).items.set([row]);
    TestBed.inject(AccountsService).accounts.set([
      account(),
      account({ id: 2, name: 'Test Current' }),
    ]);
    TestBed.inject(CategoriesService).categories.set([]);
    TestBed.inject(Dialog).open(TxDetail, {
      data: { row, changed: vi.fn(), reload: vi.fn() },
      injector: TestBed.inject(Injector),
      ...FRAME_CONFIG,
    });
    http.expectOne('/api/people').flush({ items: people });
    http.match((r) => r.url.startsWith('/api/people/row-suggestions')).forEach((r) => r.flush({ items: [] }));
    tick();
  }

  // The payee's rows as the API returns them: newest first, this row among them.
  function answer(items: Transaction[], total = items.length, offset = 0, limit = 4, amount_paise = items.reduce((n, t) => n + t.amount_paise, 0)) {
    const req = http.expectOne(
      (r) => r.url === '/api/transactions' && r.params.get('party_id') === '5',
    );
    expect(req.request.params.get('limit')).toBe(String(limit));
    expect(req.request.params.get('offset')).toBe(String(offset));
    req.flush({ items, total, amount_paise, limit, offset });
    tick();
  }

  it('asks for no past payments when the row has no payee', () => {
    open(txn({ id: 10 }));
    expect(section()?.querySelector('h3')).toBeFalsy();
  });

  it('lists the last three other payments to the payee, with their count', () => {
    open();
    answer([HERE, past(1), past(2), past(3)], 9);
    expect(flat(section()!.querySelector('h3'))).toBe('Past payments to Test Payee One');
    expect(flat(section())).toContain('8 rows');
    expect(rows(section()!)).toHaveLength(3);
    expect(rows(section()!)[0]).toContain('Test Savings');
    expect(rows(section()!)[0]).toContain('No person');
    expect(rows(section()!)[0]).toContain('−₹123.45');
  });

  it('says what the other payments come to, without this row', () => {
    open();
    answer([HERE, past(1), past(2), past(3)], 9, 0, 4, 1_000_000);
    expect(flat(section()!.querySelector('.hint'))).toBe('8 rows · ₹9,876.55');
  });

  it('says whose choice a past row person is, set by you or linked by you', () => {
    open();
    answer([
      HERE,
      past(1, { person_name: 'Test Person One', person_source: 'manual' }),
      past(2, { person_name: 'Test Person One', person_source: 'link' }),
      past(3, { person_name: 'Test Person One', person_source: null }),
    ]);
    expect(rows(section()!).map((r) => /Test Person One( · (set|linked) by you)?/.exec(r)?.[0])).toEqual([
      'Test Person One · set by you',
      'Test Person One · linked by you',
      'Test Person One',
    ]);
  });

  it('shows the person a past row went to, and a credit as plus', () => {
    open();
    answer(
      [
        HERE,
        past(1, {
          person_name: 'Test Person One',
          direction: 'credit',
          amount_paise: 50_000,
          account_id: 2,
        }),
      ],
      2,
    );
    expect(rows(section()!)[0]).toContain('Test Person One');
    expect(rows(section()!)[0]).toContain('Test Current');
    expect(rows(section()!)[0]).toContain('+₹500.00');
  });

  it('does not list the open row among its own past payments', () => {
    open();
    answer([HERE, past(1)], 2);
    expect(rows(section()!)).toHaveLength(1);
    expect(flat(section())).toContain('1 row');
  });

  it('shows nothing when the payee has only this row', () => {
    open();
    answer([HERE], 1);
    expect(section()?.querySelector('h3')).toBeNull();
  });

  it('offers no Show all when three or fewer others fit', () => {
    open();
    answer([HERE, past(1), past(2), past(3)], 4);
    expect(buttonIn(section()!, 'Show all 3')).toBeUndefined();
  });

  it('says so when the history cannot be read, and tries again on request', () => {
    open();
    http
      .expectOne((r) => r.params.get('party_id') === '5')
      .flush({}, { status: 500, statusText: 'Server Error' });
    tick();
    expect(flat(section())).toContain('Past payments could not be loaded.');
    buttonIn(section()!, 'Try again')!.click();
    tick();
    answer([HERE, past(1)], 2);
    expect(rows(section()!)).toHaveLength(1);
  });

  // A bulk apply or its undo changes the payee's other rows, which this list shows.
  describe('after a bulk apply to similar rows', () => {
    const PERSON = person({ id: 1, name: 'Test Person One' });
    const given = (id: number) => past(id, { person_id: 1, person_name: 'Test Person One', person_source: 'manual' });

    function applyToSimilar() {
      open(HERE, [PERSON]);
      answer([HERE, past(1), past(2)], 3);
      choose(document.querySelector<HTMLSelectElement>('#d-person-pick')!, '1');
      http.expectOne('/api/transactions/10').flush({ ...HERE, person_id: 1, person_name: 'Test Person One' });
      http
        .expectOne('/api/transactions/10/similar?for=person&include_manual=true')
        .flush(similarRows([past(1), past(2)]));
      tick();
      document.querySelector<HTMLButtonElement>('app-similar-panel button.apply')!.click();
      const previous = [
        { id: 1, value: null, source: null },
        { id: 2, value: null, source: null },
      ];
      http.expectOne('/api/transactions/10/similar/apply').flush({ changed: 2, previous });
      tick();
    }

    it('asks for the payee rows again and shows who they now have', () => {
      applyToSimilar();
      answer([HERE, given(1), given(2)], 3);
      expect(rows(section()!)[0]).toContain('Test Person One · set by you');
      expect(rows(section()!)[1]).toContain('Test Person One · set by you');
    });

    it('keeps the rows on screen while it asks again', () => {
      applyToSimilar();
      expect(rows(section()!)).toHaveLength(2);
      answer([HERE, given(1), given(2)], 3);
    });

    it('asks again after Undo, and shows the rows without the person', () => {
      applyToSimilar();
      answer([HERE, given(1), given(2)], 3);
      buttonIn(document.querySelector('app-tx-detail')!, 'Undo')!.click();
      http.expectOne('/api/transactions/similar/undo').flush({ restored: 2 });
      tick();
      answer([HERE, past(1), past(2)], 3);
      expect(rows(section()!)[0]).toContain('No person');
    });

    it('does not ask again when the dialog only opens', () => {
      open(HERE, [PERSON]);
      answer([HERE, past(1)], 2);
      http.expectNone((r) => r.url === '/api/transactions');
    });
  });

  describe('Show all', () => {
    function openAll(total = 9) {
      open();
      answer([HERE, past(1), past(2), past(3)], total);
      const button = buttonIn(section()!, `Show all ${total - 1}`)!;
      button.focus();
      button.click();
      tick();
      return button;
    }

    it('opens a second popup with every payment, the open row too', () => {
      openAll();
      answer([HERE, past(1), past(2), past(3), past(4)], 5, 0, 50);
      expect(flat(all()!.querySelector('h2'))).toBe('All payments to Test Payee One');
      expect(rows(all()!)).toHaveLength(5);
      expect(flat(all())).toContain('5 rows');
    });

    it('Back closes it and gives the focus back to Show all, leaving the first popup open', () => {
      const button = openAll();
      answer([HERE, past(1)], 2, 0, 50);
      all()!.querySelector<HTMLButtonElement>('button[aria-label="Back to the transaction"]')!.click();
      tick();
      expect(all()).toBeNull();
      expect(document.querySelector('app-tx-detail')).not.toBeNull();
      expect(document.activeElement).toBe(button);
    });

    it('loads the next page on Show more, and drops the button when all are in', () => {
      openAll(120);
      const first = Array.from({ length: 50 }, (_, i) => past(i + 1));
      answer(first, 120, 0, 50);
      expect(rows(all()!)).toHaveLength(50);
      buttonIn(all()!, 'Show more')!.click();
      tick();
      answer(
        Array.from({ length: 50 }, (_, i) => past(i + 51)),
        120,
        50,
        50,
      );
      expect(rows(all()!)).toHaveLength(100);
      buttonIn(all()!, 'Show more')!.click();
      tick();
      answer(
        Array.from({ length: 20 }, (_, i) => past(i + 101)),
        120,
        100,
        50,
      );
      expect(rows(all()!)).toHaveLength(120);
      expect(buttonIn(all()!, 'Show more')).toBeUndefined();
    });

    it('closes with Escape, back to the first popup', () => {
      openAll();
      answer([HERE, past(1)], 2, 0, 50);
      // The CDK reads the key code, not the key name.
      all()!.dispatchEvent(
        new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27, bubbles: true }),
      );
      tick();
      expect(all()).toBeNull();
      expect(document.querySelector('app-tx-detail')).not.toBeNull();
    });
  });

  // A past payment opens its own details over the popup that lists it.
  describe('a past payment', () => {
    const details = () => [...document.querySelectorAll('app-tx-detail')] as HTMLElement[];

    async function openPast(scope: () => HTMLElement) {
      const button = scope().querySelector<HTMLButtonElement>('.past-row button')!;
      button.focus();
      button.click();
      await vi.waitFor(() => expect(details()).toHaveLength(2));
      tick();
      // The new popup asks for its own people and its own payee's rows; nothing to say.
      http.match((r) => r.url === '/api/people').forEach((r) => r.flush({ items: [] }));
      http
        .match((r) => r.url.startsWith('/api/people/row-suggestions'))
        .forEach((r) => r.flush({ items: [] }));
      http
        .match((r) => r.url === '/api/transactions')
        .forEach((r) => r.flush({ items: [], total: 0, amount_paise: 0, limit: 4, offset: 0 }));
      tick();
      return button;
    }

    it('opens its details when pressed in the last three, over the first popup', async () => {
      open();
      answer([HERE, past(1), past(2), past(3)], 9);
      await openPast(() => section()!);
      expect(details()).toHaveLength(2);
      expect(flat(details()[1].querySelector('.when'))).toContain('29 Feb 2026');
    });

    it('opens its details when pressed in the list of all, over that popup', async () => {
      open();
      answer([HERE, past(1), past(2), past(3)], 9);
      buttonIn(section()!, 'Show all 8')!.click();
      tick();
      answer([HERE, past(1), past(2)], 3, 0, 50);
      await openPast(() => all()!);
      expect(all()).not.toBeNull();
      expect(details()).toHaveLength(2);
    });

    // Change a past row from the list of all, close it, and open the same row again from that list.
    async function editThenReopen(inList: boolean) {
      const old = past(2, { note: 'Old note' });
      open();
      if (inList) TestBed.inject(TransactionsService).items.set([HERE, old]);
      answer([HERE, past(1), past(2), past(3)], 9);
      buttonIn(section()!, 'Show all 8')!.click();
      tick();
      answer([old], 1, 0, 50);
      await openPast(() => all()!);
      buttonIn(details()[1], 'Clear note')!.click();
      http.expectOne('/api/transactions/2').flush({ ...old, note: null });
      tick();
      details()[1].querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click();
      tick();
      expect(details()).toHaveLength(1);
      await openPast(() => all()!);
      return details()[1];
    }

    it('shows what was saved when a row from the list of all is opened again, a row the list does not hold', async () => {
      const again = await editThenReopen(false);
      expect(again.querySelector<HTMLTextAreaElement>('#d-note-text')!.value).toBe('');
    });

    it('shows what was saved when a row from the list of all is opened again, a row the list holds', async () => {
      const again = await editThenReopen(true);
      expect(again.querySelector<HTMLTextAreaElement>('#d-note-text')!.value).toBe('');
    });

    it('closes back to the popup that listed it, with the focus on the row', async () => {
      open();
      answer([HERE, past(1), past(2), past(3)], 9);
      const button = await openPast(() => section()!);
      details()[1].querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click();
      tick();
      expect(details()).toHaveLength(1);
      expect(document.activeElement).toBe(button);
    });
  });
});
