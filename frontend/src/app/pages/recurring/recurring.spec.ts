import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Occurrence, Series } from '../../models/recurring';
import { formatInr } from '../../shared/inr';
import { buttonIn, flat } from '../../testing/dialog-helpers';
import { series } from '../../testing/series-fixture';
import { Recurring } from './recurring';

describe('Recurring page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Recurring>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Recurring],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Recurring);
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => flat(root());
  const cards = () => [...root().querySelectorAll('li.series')];
  const names = () => cards().map((c) => flat(c.querySelector('h3')));
  const card = (name: string) => cards().find((c) => flat(c.querySelector('h3')) === name)!;
  const fact = (name: string, label: string) =>
    flat([...card(name).querySelectorAll('dl > div')].find((d) => flat(d.querySelector('dt')) === label)?.querySelector('dd'));
  const tab = (label: string) => buttonIn(root().querySelector('nav.tabs')!, label)!;

  function show(items: Series[]) {
    http.expectOne('/api/recurring').flush({ items });
    fixture.detectChanges();
  }

  const emi = () => series({ id: 1, party_name: 'Test Lender One' });
  const rent = () =>
    series({
      id: 2,
      party_name: 'Test Landlord',
      status: 'confirmed',
      expected_amount_paise: 2500000,
      due_day: null,
      next_due: '2026-05-10',
    });
  const old = () => series({ id: 3, party_name: 'Test Gym', status: 'dismissed', next_due: null });

  describe('states', () => {
    it('says it is loading while the request is out', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading the recurring payments');
      http.expectOne('/api/recurring').flush({ items: [] });
    });

    it('says what to do when nothing was found', () => {
      show([]);
      expect(text()).toContain('No recurring payments yet');
      expect(root().querySelector('a')?.getAttribute('href')).toBe('/imports');
      expect(cards().length).toBe(0);
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/recurring').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not load the recurring payments');
      buttonIn(root(), 'Retry')!.click();
      show([emi()]);
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(names()).toEqual(['Test Lender One']);
    });
  });

  describe('tabs', () => {
    it('opens on Suggested and counts each tab', () => {
      show([emi(), rent(), old()]);
      expect(names()).toEqual(['Test Lender One']);
      expect(tab('Suggested (1)').getAttribute('aria-pressed')).toBe('true');
      expect(tab('Confirmed (1)').getAttribute('aria-pressed')).toBe('false');
      expect(tab('Dismissed (1)')).toBeDefined();
      expect(text()).toContain('1 confirmed. 1 suggested and waiting for you.');
    });

    it('shows the series of the tab pressed', () => {
      show([emi(), rent(), old()]);
      tab('Confirmed (1)').click();
      fixture.detectChanges();
      expect(names()).toEqual(['Test Landlord']);
      tab('Dismissed (1)').click();
      fixture.detectChanges();
      expect(names()).toEqual(['Test Gym']);
    });

    it('says what an empty tab means', () => {
      show([emi()]);
      tab('Confirmed (0)').click();
      fixture.detectChanges();
      expect(text()).toContain('Nothing confirmed yet');
      buttonIn(root(), 'Show suggestions')!.click();
      fixture.detectChanges();
      expect(names()).toEqual(['Test Lender One']);
      tab('Dismissed (0)').click();
      fixture.detectChanges();
      expect(text()).toContain('Nothing dismissed');
    });

    it('says when no suggestion is waiting', () => {
      show([rent()]);
      expect(text()).toContain('No suggestions waiting');
    });
  });

  describe('a series', () => {
    it('shows the amount, schedule, account, next due date and what was seen', () => {
      show([emi()]);
      expect(fact('Test Lender One', 'Expected amount')).toBe(formatInr(1250000));
      expect(fact('Test Lender One', 'Repeats')).toBe('Every month Day 5 of the month, or the next working day');
      expect(fact('Test Lender One', 'Account')).toBe('Test Account One');
      expect(fact('Test Lender One', 'Next due')).toBe('05 May 2026');
      expect(fact('Test Lender One', 'Seen')).toBe('6 payments, 05 Nov 2025 to 05 Apr 2026');
      expect(flat(card('Test Lender One'))).toContain('Debit');
    });

    it('says a day of 29 to 31 means the last day of a shorter month', () => {
      show([series({ due_day: 31 })]);
      expect(fact('Test Lender One', 'Repeats')).toBe(
        'Every month Day 31, or the last day of a shorter month, or the next working day',
      );
    });

    it('calls a next due date a guess when the day varies', () => {
      show([rent()]);
      tab('Confirmed (1)').click();
      fixture.detectChanges();
      expect(fact('Test Landlord', 'Repeats')).toBe('Every month The day varies');
      expect(fact('Test Landlord', 'Next due')).toBe('10 May 2026 A guess: the day varies');
    });

    it('needs no day for a weekly series, and its date is not a guess', () => {
      show([series({ cadence: 'weekly', due_day: null, next_due: '2026-04-27' })]);
      expect(fact('Test Lender One', 'Repeats')).toBe('Every week');
      expect(fact('Test Lender One', 'Next due')).toBe('27 Apr 2026');
    });

    it('marks a credit as Credit', () => {
      show([series({ direction: 'credit' })]);
      expect(flat(card('Test Lender One'))).toContain('Credit');
    });

    const due = (...states: Occurrence['state'][]): Occurrence[] =>
      states.map((state, i) => ({ date: `2026-0${i + 5}-05`, state }));

    it('says how many payments were missed, in words', () => {
      show([
        series({ missed: 1, expected: due('missed') }),
        series({ id: 2, party_name: 'Test Lender Two', missed: 2, expected: due('missed', 'missed') }),
      ]);
      expect(flat(card('Test Lender One'))).toContain('1 payment missed');
      expect(flat(card('Test Lender Two'))).toContain('2 payments missed');
    });

    it('shows no missed marker when nothing was missed', () => {
      show([series({ expected: due('paid', 'upcoming') })]);
      expect(flat(card('Test Lender One'))).not.toContain('missed');
    });

    it('does not call a payment missed where no statement covers its date; it says "No statement" in grey', () => {
      show([series({ missed: 2, expected: due('no_statement', 'no_statement') })]);
      const c = card('Test Lender One');
      expect(flat(c)).not.toContain('missed');
      const badge = [...c.querySelectorAll('app-badge')].find((b) => flat(b).includes('No statement'))!;
      expect(flat(badge)).toBe('No statement for 2 payments');
      expect(badge.getAttribute('data-tone')).toBe('neutral');
    });

    it('shows missed in red and no statement in grey side by side, each with its own count', () => {
      show([series({ missed: 2, expected: due('paid', 'missed', 'no_statement') })]);
      const badges = [...card('Test Lender One').querySelectorAll('app-badge')];
      const missed = badges.find((b) => flat(b) === '1 payment missed')!;
      const unknown = badges.find((b) => flat(b) === 'No statement for 1 payment')!;
      expect(missed.getAttribute('data-tone')).toBe('expense');
      expect(unknown.getAttribute('data-tone')).toBe('neutral');
    });

    it('shows drift with the amount paid, the date and what the new amount means', () => {
      show([series({ drift_paise: 50000, drift_date: '2026-04-06' })]);
      const c = flat(card('Test Lender One'));
      expect(c).toContain(`Last paid ${formatInr(50000)} more than expected`);
      expect(c).toContain(`On 06 Apr 2026 this payee was paid ${formatInr(1300000)} instead of ${formatInr(1250000)}`);
      expect(c).toContain('its own suggestion after three payments');
    });

    it('says less when the newer payment was lower', () => {
      show([series({ drift_paise: -20000, drift_date: '2026-04-06' })]);
      expect(flat(card('Test Lender One'))).toContain(`Last paid ${formatInr(20000)} less than expected`);
      expect(flat(card('Test Lender One'))).toContain(`was paid ${formatInr(1230000)} instead of`);
    });

    it('shows a dismissed series with no next due date', () => {
      show([old()]);
      tab('Dismissed (1)').click();
      fixture.detectChanges();
      expect([...card('Test Gym').querySelectorAll('dt')].map((d) => flat(d))).not.toContain('Next due');
    });

    it('says an undone import left no payments', () => {
      show([series({ occurrences: 0, first_date: null, last_date: null, next_due: null })]);
      expect(fact('Test Lender One', 'Seen')).toBe('No payments left. An import was undone.');
      expect(fact('Test Lender One', 'Next due')).toBe('—');
    });

    it('says "1 payment" for a single occurrence', () => {
      show([series({ occurrences: 1 })]);
      expect(fact('Test Lender One', 'Seen')).toContain('1 payment,');
    });
  });

  describe('actions', () => {
    it('offers Confirm and Dismiss on a suggestion, naming the payee for a screen reader', () => {
      show([emi()]);
      expect(root().querySelector('button[aria-label="Confirm the every month payment to Test Lender One"]')).not.toBeNull();
      expect(root().querySelector('button[aria-label="Dismiss the every month payment to Test Lender One"]')).not.toBeNull();
    });

    it('says "from" for a credit', () => {
      show([series({ direction: 'credit' })]);
      expect(root().querySelector('button[aria-label="Confirm the every month payment from Test Lender One"]')).not.toBeNull();
    });

    it('offers only Dismiss on a confirmed series and only Confirm on a dismissed one', () => {
      show([rent(), old()]);
      tab('Confirmed (1)').click();
      fixture.detectChanges();
      expect(buttonIn(card('Test Landlord'), 'Dismiss')).toBeDefined();
      expect(buttonIn(card('Test Landlord'), 'Confirm')).toBeUndefined();
      tab('Dismissed (1)').click();
      fixture.detectChanges();
      expect(buttonIn(card('Test Gym'), 'Confirm')).toBeDefined();
      expect(buttonIn(card('Test Gym'), 'Dismiss')).toBeUndefined();
    });

    it('confirms: the series moves to Confirmed and a notice says what it does', () => {
      show([emi()]);
      buttonIn(card('Test Lender One'), 'Confirm')!.click();
      const req = http.expectOne('/api/recurring/1/confirm');
      expect(req.request.method).toBe('POST');
      req.flush({ ...emi(), status: 'confirmed' });
      fixture.detectChanges();
      expect(text()).toContain('Confirmed. New payments that fit join it.');
      expect(cards().length).toBe(0);
      expect(tab('Confirmed (1)')).toBeDefined();
      tab('Confirmed (1)').click();
      fixture.detectChanges();
      expect(names()).toEqual(['Test Lender One']);
    });

    it('dismisses and says it will not be suggested again', () => {
      show([emi()]);
      buttonIn(card('Test Lender One'), 'Dismiss')!.click();
      http.expectOne('/api/recurring/1/dismiss').flush({ ...emi(), status: 'dismissed', next_due: null });
      fixture.detectChanges();
      expect(text()).toContain('Dismissed. It will not be suggested again.');
      expect(tab('Dismissed (1)')).toBeDefined();
    });

    it('confirms a dismissed series after all', () => {
      show([old()]);
      tab('Dismissed (1)').click();
      fixture.detectChanges();
      buttonIn(card('Test Gym'), 'Confirm')!.click();
      http.expectOne('/api/recurring/3/confirm').flush({ ...old(), status: 'confirmed', next_due: '2026-05-05' });
      fixture.detectChanges();
      expect(text()).toContain('Confirmed.');
      expect(tab('Confirmed (1)')).toBeDefined();
    });

    it('disables the buttons while a decision is out, so it cannot be sent twice', () => {
      show([emi(), series({ id: 2, party_name: 'Test Lender Two' })]);
      buttonIn(card('Test Lender One'), 'Confirm')!.click();
      fixture.detectChanges();
      expect(buttonIn(card('Test Lender Two'), 'Confirm')!.disabled).toBe(true);
      http.expectOne('/api/recurring/1/confirm').flush({ ...emi(), status: 'confirmed' });
      fixture.detectChanges();
      expect(buttonIn(card('Test Lender Two'), 'Confirm')!.disabled).toBe(false);
    });

    it('shows a refusal on its own card and keeps the series where it was', () => {
      show([emi(), series({ id: 2, party_name: 'Test Lender Two' })]);
      buttonIn(card('Test Lender One'), 'Dismiss')!.click();
      http.expectOne('/api/recurring/1/dismiss').flush('boom', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(flat(card('Test Lender One').querySelector('[role="alert"]'))).toBe('That did not work. Try again.');
      expect(card('Test Lender Two').querySelector('[role="alert"]')).toBeNull();
      expect(names()).toEqual(['Test Lender One', 'Test Lender Two']);
      expect(buttonIn(card('Test Lender One'), 'Dismiss')!.disabled).toBe(false);
    });

    it('reloads the list when the series no longer exists', () => {
      show([emi()]);
      buttonIn(card('Test Lender One'), 'Confirm')!.click();
      http
        .expectOne('/api/recurring/1/confirm')
        .flush({ detail: { code: 'unknown_series', message: 'That recurring payment no longer exists.' } }, { status: 404, statusText: 'Not Found' });
      fixture.detectChanges();
      expect(flat(card('Test Lender One').querySelector('[role="alert"]'))).toBe('That recurring payment no longer exists.');
      http.expectOne('/api/recurring').flush({ items: [] });
      fixture.detectChanges();
      expect(text()).toContain('No recurring payments yet');
    });

    it('clears a notice when another tab is opened', () => {
      show([emi(), rent()]);
      buttonIn(card('Test Lender One'), 'Dismiss')!.click();
      http.expectOne('/api/recurring/1/dismiss').flush({ ...emi(), status: 'dismissed', next_due: null });
      fixture.detectChanges();
      expect(text()).toContain('Dismissed.');
      tab('Confirmed (1)').click();
      fixture.detectChanges();
      expect(text()).not.toContain('Dismissed. It will not');
    });
  });
});
