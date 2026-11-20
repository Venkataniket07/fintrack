import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { MarkedPayee, Party } from '../../models/party';
import { OwnPayee } from '../../models/transfer';
import { PartiesService } from '../../parties.service';
import { Snackbar } from '../../shared/snackbar';
import { party } from '../../testing/party-fixture';
import { ownPayee } from '../../testing/transfer-fixture';
import { OwnPayees } from './own-payees';

const OFFERS = '/api/transfers/own-payees';
const ANSWER = '/api/transfers/own-payees/answer';
const MINE = '/api/people/mine';

const marked = (over: Partial<MarkedPayee> = {}): MarkedPayee => ({
  payee_id: 7,
  payee_name: 'Test User',
  save_id: 9,
  saved_at: '2026-10-22T08:00:00+00:00',
  ...over,
});

describe('Own payees on the Accounts page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<OwnPayees>;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(OwnPayees);
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ').trim() ?? '';
  const cards = () => [...root().querySelectorAll<HTMLElement>('section.card')];
  const rows = (card: number) => [...cards()[card].querySelectorAll<HTMLElement>('.mini')];
  const button = (label: string, row = 0, card = 0) =>
    [...rows(card)[row].querySelectorAll('button')].find((b) => b.textContent?.trim() === label)!;
  const bar = () => TestBed.inject(Snackbar);
  const pickerSelect = () => root().querySelector<HTMLSelectElement>('select')!;
  const pickerButton = () =>
    root().querySelector<HTMLButtonElement>('.pick > button:not(.sel-btn)')!;
  // Tick the payees with these ids in the list, as clicking them in the drawn list does.
  function tickPayees(...ids: number[]) {
    for (const o of pickerSelect().options) o.selected = ids.includes(Number(o.value));
    pickerSelect().dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  function show(
    offers: OwnPayee[] = [ownPayee()],
    yours: MarkedPayee[] = [],
    parties: Party[] = [],
  ) {
    http.expectOne(OFFERS).flush({ items: offers });
    http.expectOne(MINE).flush({ items: yours });
    http.expectOne('/api/parties').flush({ items: parties });
    fixture.detectChanges();
  }

  describe('Is this payee you?', () => {
    it('is titled and counts what is waiting', () => {
      show([ownPayee(), ownPayee({ payee_id: 8, payee_name: 'Test Wallet' })]);
      expect(cards()[0].querySelector('h2')?.textContent).toBe('Is this payee you?');
      expect(cards()[0].querySelector('.meta')?.textContent).toBe('2 to answer');
    });

    it('asks for each payee by name, with the transfers it was on and the last date', () => {
      show([
        ownPayee(),
        ownPayee({ payee_id: 8, payee_name: 'Test Wallet', transfers: 1, last_date: '2026-01-05' }),
      ]);
      expect(rows(0).length).toBe(2);
      expect(rows(0)[0].textContent).toContain('Test User');
      expect(rows(0)[0].textContent).toContain(
        'On 2 transfers you confirmed, the last on 12 Mar 2026',
      );
      expect(rows(0)[1].textContent).toContain(
        'On 1 transfer you confirmed, the last on 05 Jan 2026',
      );
    });

    it('shows no UPI ID: a payee is asked about by its name', () => {
      show();
      expect(text()).not.toContain('@');
      expect(text()).not.toContain('UPI');
    });

    it('says there is nothing to answer, and keeps the card, when nothing is waiting', () => {
      show([]);
      expect(cards()[0].querySelector('.meta')?.textContent).toBe('None to answer');
      expect(cards()[0].textContent).toContain('No suggestions');
      expect(cards()[0].textContent).not.toContain('A payee shows up here');
      expect(
        cards()[0].querySelector('button[aria-label="About Is this payee you?"]'),
      ).not.toBeNull();
    });

    it('says it is loading, not that nothing is waiting, until both lists arrive', () => {
      expect(cards()[0].textContent).toContain('Loading');
      expect(cards()[0].textContent).not.toContain('No suggestions');
      expect(cards()[1].textContent).toContain('Loading');
      expect(cards()[1].textContent).not.toContain('No confirmed payees');
      show([], []);
      expect(cards()[0].textContent).toContain('No suggestions');
      expect(cards()[1].textContent).toContain('No confirmed payees');
      expect(root().querySelector('[role="status"]')).toBeNull();
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne(OFFERS).flush('down', { status: 500, statusText: 'Server Error' });
      http.expectOne(MINE).flush({ items: [] });
      http.expectOne('/api/parties').flush({ items: [] });
      fixture.detectChanges();
      expect(cards()[0].querySelector('[role="alert"]')?.textContent).toContain(
        'Could not load the payees',
      );
      [...cards()[0].querySelectorAll('button')]
        .find((b) => b.textContent?.trim() === 'Retry')!
        .click();
      http.expectOne(OFFERS).flush({ items: [ownPayee()] });
      http.expectOne(MINE).flush({ items: [] });
      fixture.detectChanges();
      expect(rows(0).length).toBe(1);
      expect(root().querySelector('[role="alert"]')).toBeNull();
    });

    it('names the payee to a screen reader on each button', () => {
      show();
      expect(button('Yes, it’s me').getAttribute('aria-describedby')).toBe('own-payee-7');
      expect(root().querySelector('#own-payee-7')?.textContent).toContain('2 transfers');
    });
  });

  describe('yes', () => {
    it('reads the payee list again without showing it as loading', () => {
      const parties = TestBed.inject(PartiesService);
      show([ownPayee()]);
      button('Yes, it’s me').click();
      http.expectOne(ANSWER).flush({ save_id: 9 });
      http.expectOne(MINE).flush({ items: [marked()] });
      expect(parties.state()).toBe('ready');
      http.expectOne('/api/parties').flush({ items: [] });
    });

    it('sends the payee, takes it off the list, lists it under Your payees and says so with an Undo', () => {
      show([ownPayee(), ownPayee({ payee_id: 8, payee_name: 'Test Wallet' })]);
      button('Yes, it’s me').click();
      const req = http.expectOne(ANSWER);
      expect(req.request.body).toEqual({ payee_id: 7, answer: 'yes' });
      req.flush({ save_id: 9 });
      http.expectOne(MINE).flush({ items: [marked()] });
      http.expectOne('/api/parties').flush({ items: [party({ id: 4, name: 'Test Bank One' })] });
      fixture.detectChanges();
      expect(rows(0).length).toBe(1);
      expect(
        [...pickerSelect().querySelectorAll('option')].map((o) => o.textContent?.trim()),
      ).toEqual(['Test Bank One']);
      expect(rows(0)[0].textContent).toContain('Test Wallet');
      expect(rows(1).length).toBe(1);
      expect(rows(1)[0].textContent).toContain('Test User');
      expect(cards()[1].querySelector('.meta')?.textContent).toBe('1 payee');
      expect(bar().current()?.text).toBe(
        'Test User is you. The transfer finder counts it as your own money.',
      );
      expect(bar().current()?.undo).toBeDefined();
    });

    it('undoes the yes from the note, and then asks about that payee again', () => {
      show([ownPayee()]);
      button('Yes, it’s me').click();
      http.expectOne(ANSWER).flush({ save_id: 9 });
      http.expectOne(MINE).flush({ items: [marked()] });
      http.expectOne('/api/parties').flush({ items: [] });
      fixture.detectChanges();
      expect(rows(0).length).toBe(0);

      bar().undo();
      http
        .expectOne({ method: 'POST', url: '/api/people/links/9/undo' })
        .flush({ restored: 0, kept: 0, owners_removed: 0 });
      http.expectOne('/api/parties').flush({ items: [] });
      http.expectOne(MINE).flush({ items: [] });
      http.expectOne(OFFERS).flush({ items: [ownPayee()] });
      fixture.detectChanges();
      expect(rows(0).length).toBe(1);
      expect(rows(1).length).toBe(0);
      expect(bar().current()?.text).toBe('Undone. Test User is no longer you.');
    });

    it('keeps what it has and says why when the undo from the note is refused', () => {
      show([ownPayee()]);
      button('Yes, it’s me').click();
      http.expectOne(ANSWER).flush({ save_id: 9 });
      http.expectOne(MINE).flush({ items: [marked()] });
      http.expectOne('/api/parties').flush({ items: [] });
      bar().undo();
      http
        .expectOne('/api/people/links/9/undo')
        .flush(
          { detail: { code: 'x', message: 'That save was already undone.' } },
          { status: 409, statusText: 'Conflict' },
        );
      expect(bar().current()?.text).toBe('That save was already undone.');
    });
  });

  describe('no', () => {
    it('sends the answer, takes the payee away and promises not to ask again, with an Undo', () => {
      show();
      button('No').click();
      const req = http.expectOne(ANSWER);
      expect(req.request.body).toEqual({ payee_id: 7, answer: 'no' });
      req.flush({ save_id: null, alias_ids: [3, 4] });
      fixture.detectChanges();
      expect(rows(0).length).toBe(0);
      expect(rows(1).length).toBe(0);
      expect(bar().current()?.text).toBe('Kept. Test User will not be asked about again.');
      expect(bar().current()?.undo).toBeDefined();
    });

    it('Undo sends the UPI IDs the No was kept for, then offers the payee again', () => {
      show();
      button('No').click();
      http.expectOne(ANSWER).flush({ save_id: null, alias_ids: [3, 4] });
      bar().undo();
      const req = http.expectOne(`${ANSWER}/undo`);
      expect(req.request.body).toEqual({ alias_ids: [3, 4] });
      req.flush({ restored: 2 });
      http.expectOne(OFFERS).flush({ items: [ownPayee()] });
      fixture.detectChanges();
      expect(bar().current()?.text).toBe('Put back. Test User can be asked about again.');
      expect(rows(0).length).toBe(1);
    });

    it('says why when the No could not be taken back', () => {
      show();
      button('No').click();
      http.expectOne(ANSWER).flush({ save_id: null, alias_ids: [3] });
      bar().undo();
      http
        .expectOne(`${ANSWER}/undo`)
        .flush(
          { detail: { code: 'x', message: 'Could not do that.' } },
          { status: 409, statusText: 'Conflict' },
        );
      expect(bar().current()?.text).toBe('Could not do that.');
    });
  });

  describe('while it is being saved, and when it fails', () => {
    it('disables the buttons until the answer comes back, one answer at a time', () => {
      show([ownPayee(), ownPayee({ payee_id: 8, payee_name: 'Test Wallet' })]);
      button('Yes, it’s me').click();
      fixture.detectChanges();
      expect(button('Yes, it’s me').disabled).toBe(true);
      expect(button('No').disabled).toBe(true);
      expect(button('Yes, it’s me', 1).disabled).toBe(true);
      http.expectOne(ANSWER).flush({ save_id: 9 });
      http.expectOne(MINE).flush({ items: [] });
      http.expectOne('/api/parties').flush({ items: [] });
    });

    it('keeps the payee, shows the reason beside it and lets the user try again', () => {
      show();
      button('No').click();
      http
        .expectOne(ANSWER)
        .flush(
          { detail: { code: 'not_offered', message: 'That payee is not on the list. Reload it.' } },
          { status: 404, statusText: 'Not Found' },
        );
      fixture.detectChanges();
      expect(rows(0).length).toBe(1);
      expect(rows(0)[0].querySelector('[role="alert"]')?.textContent).toContain(
        'That payee is not on the list. Reload it.',
      );
      expect(button('No').disabled).toBe(false);
      expect(bar().current()).toBeNull();
    });

    it('gives a general reason when the server gave none', () => {
      show();
      button('Yes, it’s me').click();
      http.expectOne(ANSWER).flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(rows(0)[0].querySelector('[role="alert"]')?.textContent).toContain(
        'Could not save that. Try again.',
      );
    });
  });

  describe('a payee that was not offered', () => {
    const payees = () => [
      party({ id: 3, kind: 'merchant', name: 'Test Shop One' }),
      party({ id: 4, kind: 'institution', name: 'Test Bank One' }),
      party({ id: 5, kind: 'person', name: 'Test Person One' }),
      party({ id: 6, kind: 'self', name: 'Test Me' }),
    ];

    it('can be chosen from the list of payees, which holds no person and not the user', () => {
      show([], [], payees());
      const names = [...pickerSelect().querySelectorAll('option')].map((o) =>
        o.textContent?.trim(),
      );
      expect(names).toEqual(['Test Shop One', 'Test Bank One']);
    });

    it('waits for a choice before the button works', () => {
      show([], [], payees());
      expect(pickerButton().disabled).toBe(true);
      tickPayees(3);
      expect(pickerButton().disabled).toBe(false);
    });

    it('marks the chosen payee as yours, lists it and says so with an Undo', () => {
      show([], [], payees());
      tickPayees(3);
      pickerButton().click();
      const req = http.expectOne({ method: 'POST', url: MINE });
      expect(req.request.body).toEqual({ payee_id: 3 });
      req.flush({ save_id: 12 });
      http
        .expectOne(MINE)
        .flush({ items: [marked({ payee_id: 3, payee_name: 'Test Shop One', save_id: 12 })] });
      http.expectOne('/api/parties').flush({ items: [payees()[1]] });
      http.expectOne(OFFERS).flush({ items: [] });
      fixture.detectChanges();
      expect(rows(1)[0].textContent).toContain('Test Shop One');
      expect(bar().current()?.text).toBe(
        'Test Shop One is you. The transfer finder counts it as your own money.',
      );
      expect(bar().current()?.undo).toBeDefined();
      expect(pickerSelect().selectedOptions.length).toBe(0);
    });

    it('shows why when the mark is refused, and keeps the choice', () => {
      show([], [], payees());
      tickPayees(3);
      pickerButton().click();
      http
        .expectOne({ method: 'POST', url: MINE })
        .flush(
          {
            detail: {
              code: 'owned_by_other',
              message: 'A UPI ID of this payee already belongs to a person.',
            },
          },
          { status: 409, statusText: 'Conflict' },
        );
      fixture.detectChanges();
      expect(cards()[0].querySelector('[role="alert"]')?.textContent).toContain(
        'already belongs to a person',
      );
      expect(pickerButton().disabled).toBe(false);
    });

    it('marks several ticked payees at once, one request each, and says so once with one Undo', () => {
      show([], [], payees());
      tickPayees(3, 4);
      pickerButton().click();
      http.expectOne({ method: 'POST', url: MINE }).flush({ save_id: 12 });
      http.expectOne({ method: 'POST', url: MINE }).flush({ save_id: 13 });
      for (const r of http.match(MINE)) r.flush({ items: [] });
      for (const r of http.match('/api/parties')) r.flush({ items: [] });
      http.expectOne(OFFERS).flush({ items: [] });
      fixture.detectChanges();
      expect(bar().current()?.text).toBe(
        '2 payees are you. The transfer finder counts them as your own money.',
      );
      bar().current()?.undo?.run();
      http.expectOne({ method: 'POST', url: '/api/people/links/12/undo' }).flush({});
      http.expectOne({ method: 'POST', url: '/api/people/links/13/undo' }).flush({});
      for (const r of http.match(() => true)) r.flush({ items: [] });
    });

    it('keeps ticked only the payees that were refused', () => {
      show([], [], payees());
      tickPayees(3, 4);
      pickerButton().click();
      http.expectOne({ method: 'POST', url: MINE }).flush({ save_id: 12 });
      http
        .expectOne({ method: 'POST', url: MINE })
        .flush(
          {
            detail: {
              code: 'owned_by_other',
              message: 'A UPI ID of this payee already belongs to a person.',
            },
          },
          { status: 409, statusText: 'Conflict' },
        );
      for (const r of http.match(MINE)) r.flush({ items: [] });
      for (const r of http.match('/api/parties')) r.flush({ items: [payees()[1]] });
      http.expectOne(OFFERS).flush({ items: [] });
      fixture.detectChanges();
      expect([...pickerSelect().selectedOptions].map((o) => o.value)).toEqual(['4']);
      expect(cards()[0].querySelector('[role="alert"]')?.textContent).toContain(
        'already belongs to a person',
      );
    });
  });

  describe('Your payees', () => {
    it('lists the payees you said are you, with the day, and counts them', () => {
      show(
        [],
        [
          marked(),
          marked({
            payee_id: 8,
            payee_name: 'Test Wallet',
            save_id: 10,
            saved_at: '2026-10-09T10:00:00+00:00',
          }),
        ],
      );
      expect(cards()[1].querySelector('h2')?.textContent).toBe('Your payees');
      expect(cards()[1].querySelector('.meta')?.textContent).toBe('2 payees');
      expect(rows(1)[0].textContent).toContain('Test User');
      expect(rows(1)[0].textContent).toContain('You said yes on 22 Oct 2026');
      expect(rows(1)[1].textContent).toContain('You said yes on 09 Oct 2026');
    });

    it('says there are no confirmed payees, with a count of none, and explains the list behind an info icon', () => {
      show([], []);
      expect(cards()[1].querySelector('.meta')?.textContent).toBe('0 payees');
      expect(cards()[1].textContent).toContain('No confirmed payees');
      expect(cards()[1].textContent).not.toContain('A person’s payee never counts here.');
      expect(cards()[1].querySelector('button[aria-label="About Your payees"]')).not.toBeNull();
    });

    it('takes a payee back with Undo, then lists it under the questions again', () => {
      show([], [marked()]);
      expect(button('Undo', 0, 1).getAttribute('aria-label')).toBe('Undo: Test User is you');
      button('Undo', 0, 1).click();
      http
        .expectOne({ method: 'POST', url: '/api/people/links/9/undo' })
        .flush({ restored: 0, kept: 0, owners_removed: 0 });
      http.expectOne('/api/parties').flush({ items: [] });
      http.expectOne(MINE).flush({ items: [] });
      http.expectOne(OFFERS).flush({ items: [ownPayee()] });
      fixture.detectChanges();
      expect(rows(1).length).toBe(0);
      expect(rows(0).length).toBe(1);
      expect(bar().current()?.text).toBe('Undone. Test User is no longer you.');
    });

    it('keeps the payee and says why when the undo is refused', () => {
      show([], [marked()]);
      button('Undo', 0, 1).click();
      http
        .expectOne('/api/people/links/9/undo')
        .flush(
          { detail: { code: 'x', message: 'That save was already undone.' } },
          { status: 409, statusText: 'Conflict' },
        );
      fixture.detectChanges();
      expect(rows(1).length).toBe(1);
      expect(rows(1)[0].querySelector('[role="alert"]')?.textContent).toContain(
        'That save was already undone.',
      );
    });

    it('shows a plain error with a working retry when the list cannot load', () => {
      http.expectOne(OFFERS).flush({ items: [] });
      http.expectOne(MINE).flush('down', { status: 500, statusText: 'Server Error' });
      http.expectOne('/api/parties').flush({ items: [] });
      fixture.detectChanges();
      expect(cards()[1].querySelector('[role="alert"]')?.textContent).toContain(
        'Could not load your payees',
      );
      [...cards()[1].querySelectorAll('button')]
        .find((b) => b.textContent?.trim() === 'Retry')!
        .click();
      http.expectOne(OFFERS).flush({ items: [] });
      http.expectOne(MINE).flush({ items: [marked()] });
      fixture.detectChanges();
      expect(rows(1).length).toBe(1);
    });
  });
});
