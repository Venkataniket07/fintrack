import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MissedPage, MissedPair } from '../../models/transfer';
import { txn } from '../../testing/transaction-fixture';
import { link, missedPage, missedPair } from '../../testing/transfer-fixture';
import { Snackbar } from '../../shared/snackbar';
import { PossibleMisses } from './possible-misses';

const LIST = '/api/transfers/possible-misses';
const ANSWER = '/api/transfers/possible-misses/answer';

function second(): MissedPair {
  const first = missedPair();
  return missedPair({
    days_apart: 0,
    debit: {
      ...first.debit,
      transaction: txn({
        id: 50,
        direction: 'debit',
        amount_paise: 300_000,
        txn_date: '2026-09-01',
        narration: 'IMPS-TEST SECOND OUT',
      }),
    },
    credit: {
      ...first.credit,
      transaction: txn({
        id: 51,
        account_id: 2,
        direction: 'credit',
        amount_paise: 300_000,
        txn_date: '2026-09-01',
        narration: 'IMPS-TEST SECOND IN',
      }),
    },
  });
}

describe('PossibleMisses', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<PossibleMisses>;
  let decided: number;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [PossibleMisses],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(PossibleMisses);
    decided = 0;
    fixture.componentInstance.decided.subscribe(() => (decided += 1));
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const flat = (e: Element | null | undefined) => e?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  const rows = () => [...root().querySelectorAll('li.miss')];
  const buttonIn = (row: Element, label: string) =>
    [...row.querySelectorAll('button')].find((b) => b.textContent?.trim() === label)!;

  function open(items: MissedPair[], over: Partial<MissedPage> = {}) {
    http.expectOne(LIST).flush(missedPage(items, over));
    fixture.detectChanges();
  }

  it('says it is loading, and shows a plain error with a working retry', () => {
    expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading');
    http.expectOne(LIST).flush('down', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    expect(root().querySelector('[role="alert"]')?.textContent).toContain(
      'Could not load the pairs',
    );
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Retry')!.click();
    open([missedPair()]);
    expect(rows().length).toBe(1);
  });

  it('shows each pair: amount, accounts, dates, how far apart, and both narrations', () => {
    open([missedPair()], { answered: 12 });
    const row = rows()[0].textContent?.replace(/\s+/g, ' ') ?? '';
    expect(row).toContain('₹12,000.00');
    expect(row).toContain('Test Savings');
    expect(row).toContain('Test Current');
    expect(row).toContain('2 days apart');
    expect(row).toContain('no name or account number');
    expect(row).toContain('IMPS-TEST OUT NARRATION');
    expect(row).toContain('IMPS-TEST IN NARRATION');
    expect(text()).toContain('12 of 50 checked');
  });

  it('draws the debit and the credit as two legs, with the sign and colour the other screens use', () => {
    open([missedPair()]);
    const [out, into] = [...rows()[0].querySelectorAll('section.leg')];
    const part = (leg: Element) => ({
      text: leg.textContent?.replace(/\s+/g, ' ') ?? '',
      money: leg.querySelector('app-money'),
    });
    expect(part(out).text).toContain('Debit');
    expect(part(out).text).toContain('Test Savings');
    expect(part(out).text).toContain('08 Sep 2026');
    expect(part(out).text).toContain('IMPS-TEST OUT NARRATION');
    expect(part(out).money?.textContent).toBe('−₹12,000.00');
    expect(part(out).money?.getAttribute('data-tone')).toBe('expense');
    expect(part(into).text).toContain('Credit');
    expect(part(into).text).toContain('Test Current');
    expect(part(into).text).toContain('10 Sep 2026');
    expect(part(into).text).toContain('IMPS-TEST IN NARRATION');
    expect(part(into).money?.textContent).toBe('+₹12,000.00');
    expect(part(into).money?.getAttribute('data-tone')).toBe('income');
  });

  it('keeps a long narration whole instead of cutting it', () => {
    const long = 'UPI-' + 'LONGNARRATION'.repeat(12);
    const first = missedPair();
    open([
      missedPair({
        debit: {
          ...first.debit,
          transaction: txn({ ...first.debit.transaction!, narration: long }),
        },
      }),
    ]);
    expect(rows()[0].querySelector('section.leg .narr')?.textContent).toContain(long);
  });

  it('says "same day" instead of "0 days apart"', () => {
    open([second()]);
    expect(rows()[0].textContent).toContain('same day');
    expect(rows()[0].textContent).not.toContain('0 days');
  });

  it('names the pair on each button, so a screen reader can tell them apart', () => {
    open([missedPair()]);
    const labels = [...rows()[0].querySelectorAll('button')].map((b) =>
      b.getAttribute('aria-label'),
    );
    expect(labels).toEqual([
      'Yes, link the transfer of ₹12,000.00 from Test Savings to Test Current',
      'No, this is not the transfer of ₹12,000.00 from Test Savings to Test Current',
      'Skip the transfer of ₹12,000.00 from Test Savings to Test Current',
    ]);
  });

  it('Yes posts the answer, reloads, announces the link and tells the page', () => {
    open([missedPair(), second()]);
    buttonIn(rows()[0], 'Yes, link').click();
    const r = http.expectOne(ANSWER);
    expect(r.request.body).toEqual({
      debit_transaction_id: 40,
      credit_transaction_id: 41,
      answer: 'yes',
    });
    r.flush({ link: link({ status: 'confirmed', source: 'manual' }), answered: 1 });
    http.expectOne(LIST).flush(missedPage([second()], { answered: 1 }));
    fixture.detectChanges();
    expect(rows().length).toBe(1);
    expect(root().querySelector('.notice')?.textContent).toContain('Linked');
    expect(text()).toContain('1 of 50 checked');
    expect(decided).toBe(1);
  });

  describe('taking a No back', () => {
    const bar = () => TestBed.inject(Snackbar);
    const answerNo = () => {
      open([missedPair()]);
      buttonIn(rows()[0], 'No').click();
      http.expectOne(ANSWER).flush({ link: null, answered: 1 });
      http.expectOne(LIST).flush(missedPage([], { answered: 1 }));
      fixture.detectChanges();
    };

    it('offers Undo in the small note, not only a promise', () => {
      answerNo();
      expect(bar().current()?.text).toContain('will not be asked again');
      expect(bar().current()?.undo).toBeDefined();
    });

    it('Undo posts the pair, reads the list again and says the pair is back', () => {
      answerNo();
      const decidedBefore = decided;
      bar().undo();
      const req = http.expectOne(`${ANSWER}/undo`);
      expect(req.request.body).toEqual({ debit_transaction_id: 40, credit_transaction_id: 41 });
      req.flush({ answered: 0 });
      http.expectOne(LIST).flush(missedPage([missedPair()], { answered: 0 }));
      fixture.detectChanges();
      expect(bar().current()?.text).toContain('can be asked about again');
      expect(rows().length).toBe(1);
      expect(decided).toBe(decidedBefore + 1);
    });

    it('says why when it could not be taken back', () => {
      answerNo();
      bar().undo();
      http
        .expectOne(`${ANSWER}/undo`)
        .flush(
          { detail: { code: 'not_answered', message: 'That pair has no answer to take back.' } },
          { status: 404, statusText: 'Not Found' },
        );
      expect(bar().current()?.text).toBe('Not undone. That pair has no answer to take back.');
    });

    it('a Yes keeps its inline note and has no Undo', () => {
      open([missedPair()]);
      buttonIn(rows()[0], 'Yes, link').click();
      http.expectOne(ANSWER).flush({ link: link(), answered: 1 });
      http.expectOne(LIST).flush(missedPage([], { answered: 1 }));
      fixture.detectChanges();
      expect(root().querySelector('.notice')?.textContent).toContain('Linked');
      expect(bar().current()).toBeNull();
    });
  });

  it('No posts the answer and says the pair will not be asked again', () => {
    open([missedPair()]);
    buttonIn(rows()[0], 'No').click();
    const r = http.expectOne(ANSWER);
    expect(r.request.body).toEqual({
      debit_transaction_id: 40,
      credit_transaction_id: 41,
      answer: 'no',
    });
    r.flush({ link: null, answered: 1 });
    http.expectOne(LIST).flush(missedPage([], { answered: 1 }));
    fixture.detectChanges();
    expect(TestBed.inject(Snackbar).current()?.text).toContain('will not be asked again');
    expect(decided).toBe(1);
  });

  it('Skip sends nothing, moves the pair to the end and keeps it', () => {
    open([missedPair(), second()]);
    buttonIn(rows()[0], 'Skip').click();
    fixture.detectChanges();
    http.expectNone(ANSWER);
    expect(rows().map((r) => r.textContent?.includes('SECOND'))).toEqual([true, false]);
    expect(root().querySelector('.notice')?.textContent).toContain('asked again');
    expect(decided).toBe(0);
  });

  it('keeps a skipped pair at the end after the list reloads', () => {
    open([missedPair(), second()]);
    buttonIn(rows()[0], 'Skip').click();
    fixture.detectChanges();
    buttonIn(rows()[0], 'No').click(); // the second pair, now first
    http.expectOne(ANSWER).flush({ link: null, answered: 1 });
    http.expectOne(LIST).flush(missedPage([missedPair()], { answered: 1 }));
    fixture.detectChanges();
    expect(rows().length).toBe(1);
    expect(rows()[0].textContent).toContain('OUT NARRATION');
  });

  it('moves the focus to the heading once the pair is gone', async () => {
    open([missedPair()]);
    buttonIn(rows()[0], 'No').click();
    http.expectOne(ANSWER).flush({ link: null, answered: 1 });
    http.expectOne(LIST).flush(missedPage([], { answered: 1 }));
    fixture.detectChanges();
    await fixture.whenStable();
    expect(document.activeElement).toBe(root().querySelector('[data-list-heading]'));
  });

  it('shows a refusal and reloads when the pair was out of date', () => {
    open([missedPair()]);
    buttonIn(rows()[0], 'Yes, link').click();
    http
      .expectOne(ANSWER)
      .flush(
        {
          detail: { code: 'already_answered', message: 'You have already answered for this pair.' },
        },
        { status: 409, statusText: 'Conflict' },
      );
    http.expectOne(LIST).flush(missedPage([], { answered: 1 }));
    fixture.detectChanges();
    expect(text()).toContain('You have already answered for this pair.');
    expect(decided).toBe(0);
  });

  it('keeps the pair and enables the buttons again after a failure that changes nothing', () => {
    open([missedPair()]);
    buttonIn(rows()[0], 'No').click();
    http.expectOne(ANSWER).flush('down', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    expect(rows().length).toBe(1);
    expect(rows()[0].querySelector('[role="alert"]')?.textContent).toContain('That did not work');
    expect(buttonIn(rows()[0], 'No').disabled).toBe(false);
  });

  it('allows only one answer in flight at a time', () => {
    open([missedPair(), second()]);
    buttonIn(rows()[0], 'No').click();
    fixture.detectChanges();
    expect(buttonIn(rows()[1], 'No').disabled).toBe(true);
    http.expectOne(ANSWER).flush({ link: null, answered: 1 });
    http.expectOne(LIST).flush(missedPage([second()], { answered: 1 }));
  });

  it('says what it is when there is nothing to check', () => {
    open([]);
    expect(text()).toContain('Nothing to check');
  });

  it('says it is done when the pairs have all been answered', () => {
    open([], { answered: 8 });
    expect(text()).toContain('8 pairs answered');
    expect(root().querySelector('li.miss')).toBeNull();
  });

  it('has no intro paragraph: the info icon on the page says what the answers do', () => {
    open([missedPair()]);
    expect(root().querySelector('.intro')).toBeNull();
    expect(text()).not.toContain('no proof they are yours');
  });

  describe('a row as the mockup draws it', () => {
    it('is titled with the amount and the two accounts, with the dates, the gap and the reason beneath', () => {
      open([missedPair()]);
      const row = rows()[0];
      expect(flat(row.querySelector('.rt'))).toBe('₹12,000.00 · Test Savings to Test Current');
      expect(flat(row.querySelector('.rs'))).toBe('08 Sep 2026 to 10 Sep 2026 · 2 days apart · no name or account number');
    });

    it('gives the score out of 100 with a bar coloured by how strong it is', () => {
      open([missedPair({ score: 60 }), second()]);
      const [first, other] = rows();
      expect(flat(first.querySelector('.score'))).toBe('Score 60 of 100');
      const fill = first.querySelector('.score .meter i') as HTMLElement;
      expect(fill.style.width).toBe('60%');
      expect(fill.dataset['strength']).toBe('mid');
      expect(flat(other.querySelector('.score'))).toBe('Score 55 of 100');
    });

    it('names one date for a pair on the same day', () => {
      open([second()]);
      expect(flat(rows()[0].querySelector('.rs'))).not.toContain(' to ');
      expect(flat(rows()[0].querySelector('.rs'))).toContain('same day');
    });

    it('has the three answers on the row, in the mockup\'s words', () => {
      open([missedPair()]);
      expect([...rows()[0].querySelectorAll('.actions button')].map((b) => flat(b))).toEqual(['Yes, link', 'No', 'Skip']);
    });

    it('keeps the rows themselves one click away, closed to begin with', () => {
      open([missedPair()]);
      const rowsFold = rows()[0].querySelector<HTMLDetailsElement>('details.rows')!;
      expect(rowsFold.open).toBe(false);
      expect(flat(rowsFold.querySelector('summary'))).toBe('Show the rows');
      expect(rowsFold.querySelectorAll('section.leg').length).toBe(2);
    });

    it('sits in a card headed with the check and how many are done', () => {
      open([missedPair()], { answered: 12 });
      expect(flat(root().querySelector('.card .list-heading'))).toBe('Possible misses · one-off check');
      expect(flat(root().querySelector('.card .meta'))).toBe('12 of 50 checked');
    });
  });
});
