import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { Occurrence, Series } from '../../models/recurring';
import { formatInr } from '../../shared/inr';
import { Snackbar } from '../../shared/snackbar';
import { buttonIn, flat, tick } from '../../testing/dialog-helpers';
import { series } from '../../testing/series-fixture';
import { Recurring } from './recurring';
import { ImportLauncher } from '../../shared/open-import';

describe('Recurring page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<Recurring>;

  // The page reads today from the clock; the months in the tests are fixed to this day.
  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 9, 27, 12));
    await TestBed.configureTestingModule({
      imports: [Recurring],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Recurring);
    fixture.detectChanges();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
    vi.useRealTimers();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => flat(root());
  const bar = () => TestBed.inject(Snackbar);
  const card = (title: string) =>
    [...root().querySelectorAll<HTMLElement>('section.card')].find((c) => flat(c.querySelector('h2')) === title)!;
  const suggestions = () => [...card('Looks recurring?').querySelectorAll<HTMLElement>('.rev')];
  const suggestion = (name: string) => suggestions().find((r) => flat(r.querySelector('.rt')) === name)!;
  // The ones turned down sit in a fold of their own.
  const payments = () => [...card('Your recurring payments').querySelectorAll<HTMLElement>(':scope > .mini')];
  const payment = (name: string) => payments().find((r) => flat(r.querySelector('.pn')) === name)!;
  const chip = (start: string) =>
    [...root().querySelectorAll<HTMLButtonElement>('.chips button')].find((b) => flat(b).startsWith(start))!;
  const pressed = () => [...root().querySelectorAll('.chips button[aria-pressed="true"]')].map((b) => flat(b));

  function show(items: Series[]) {
    http.expectOne('/api/recurring').flush({ items });
    fixture.detectChanges();
  }

  // The suggestions are on the Review chip only.
  function showReview(items: Series[]) {
    show(items);
    chip('Review').click();
    fixture.detectChanges();
  }

  function toAll() {
    chip('All').click();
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

  describe('the page', () => {
    it('has a title with an info button in place of a lede, and the one action', () => {
      show([emi()]);
      expect(root().querySelector('h1')?.textContent).toBe('Recurring');
      expect(root().querySelector('.lede')).toBeNull();
      expect(root().querySelector('details.how')).toBeNull();
      expect(root().querySelector('app-info button')?.getAttribute('aria-label')).toBe('About Recurring');
      expect(buttonIn(root(), 'Find repeats again')).toBeDefined();
    });
  });

  describe('states', () => {
    it('says it is loading while the request is out', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading the recurring payments');
      http.expectOne('/api/recurring').flush({ items: [] });
    });

    it('says what to do when nothing was found, and still offers to look', () => {
      show([]);
      expect(text()).toContain('No recurring payments yet');
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Import a statement')!.click();
      expect(opens).toHaveBeenCalled();
      expect(buttonIn(root(), 'Find repeats again')).toBeDefined();
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/recurring').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Could not load the recurring payments');
      buttonIn(root(), 'Retry')!.click();
      show([emi()]);
      chip('Review').click();
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(suggestions().length).toBe(1);
    });
  });

  describe('Find repeats again', () => {
    it('asks the API, says how many were found and reads the list again', () => {
      show([]);
      buttonIn(root(), 'Find repeats again')!.click();
      fixture.detectChanges();
      expect(buttonIn(root(), 'Looking…')!.disabled).toBe(true);
      const req = http.expectOne({ method: 'POST', url: '/api/recurring/find' });
      req.flush({ added: 2, kept: 0, removed: 0 });
      http.expectOne('/api/recurring').flush({ items: [emi(), series({ id: 9, party_name: 'Test Lender Two' })] });
      http.match('/api/waiting').forEach((r) => r.flush({}));
      tick();
      fixture.detectChanges();
      expect(document.querySelector('app-result-dialog')?.textContent).toContain('Found 2 payments that may repeat');
      expect(document.querySelector('app-result-dialog')?.textContent).toContain('Nothing is added until you say yes.');
      expect(suggestions().length).toBe(2);
      expect(buttonIn(root(), 'Find repeats again')!.disabled).toBe(false);
    });

    it('says so when nothing new fits', () => {
      show([emi()]);
      buttonIn(root(), 'Find repeats again')!.click();
      http.expectOne('/api/recurring/find').flush({ added: 0, kept: 1, removed: 0 });
      http.expectOne('/api/recurring').flush({ items: [emi()] });
      http.match('/api/waiting').forEach((r) => r.flush({}));
      tick();
      expect(document.querySelector('app-result-dialog')?.textContent).toContain('No new repeats found');
    });

    it('shows why when it could not look, and lets the user try again', () => {
      show([emi()]);
      buttonIn(root(), 'Find repeats again')!.click();
      http.expectOne('/api/recurring/find').flush('boom', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(flat(root().querySelector('header ~ [role="alert"]'))).toBe('That did not work. Try again.');
      expect(buttonIn(root(), 'Find repeats again')!.disabled).toBe(false);
    });
  });

  describe('the chips', () => {
    const mixed = () => [
      emi(),
      rent(),
      series({ id: 4, party_name: 'Test Employer', direction: 'credit', status: 'confirmed', next_due: '2026-11-01' }),
      old(),
    ];

    it('are All, Spends, Income, Investments and Review, with the counts of what is confirmed and what waits', () => {
      show(mixed());
      expect([...root().querySelectorAll('.chips button')].map((b) => flat(b))).toEqual([
        'All · 2',
        'Spends · 1',
        'Income · 1',
        'Investments · 0',
        'Review 1',
      ]);
      expect(pressed()).toEqual(['All · 2']);
      expect(root().querySelector('.chips')?.getAttribute('aria-label')).toBe('Show');
    });

    it('Spends and Income keep the payments on that side of the money', () => {
      show(mixed());
      chip('Spends').click();
      fixture.detectChanges();
      expect(payments().map((p) => flat(p.querySelector('.pn')))).toEqual(['Test Landlord']);
      chip('Income').click();
      fixture.detectChanges();
      expect(payments().map((p) => flat(p.querySelector('.pn')))).toEqual(['Test Employer']);
      chip('All').click();
      fixture.detectChanges();
      expect(payments().length).toBe(2);
    });

    it('Investments keeps the payments whose rows are in an investment category, and Spends leaves them out', () => {
      show([
        series({ id: 1, party_name: 'Test Landlord', status: 'confirmed', next_due: '2026-11-03' }),
        series({ id: 2, party_name: 'Test Fund One', status: 'confirmed', invest: true, next_due: '2026-11-05' }),
        series({ id: 3, party_name: 'Test Employer', direction: 'credit', status: 'confirmed', next_due: '2026-11-01' }),
      ]);
      expect([...root().querySelectorAll('.chips button')].map((b) => flat(b))).toEqual([
        'All · 3',
        'Spends · 1',
        'Income · 1',
        'Investments · 1',
        'Review 0',
      ]);
      chip('Investments').click();
      fixture.detectChanges();
      expect(payments().map((p) => flat(p.querySelector('.pn')))).toEqual(['Test Fund One']);
      chip('Spends').click();
      fixture.detectChanges();
      expect(payments().map((p) => flat(p.querySelector('.pn')))).toEqual(['Test Landlord']);
    });

    it('Review keeps only the questions, full width', () => {
      show(mixed());
      chip('Review').click();
      fixture.detectChanges();
      expect(pressed()).toEqual(['Review 1']);
      expect(root().querySelector('#month-title')).toBeNull();
      expect(root().querySelector('#payments-title')).toBeNull();
      expect(suggestions().length).toBe(1);
    });

    it('every other chip leaves Looks recurring? out, so This month is the only card above the list', () => {
      show(mixed());
      for (const name of ['All', 'Spends', 'Income', 'Investments']) {
        chip(name).click();
        fixture.detectChanges();
        expect(card('Looks recurring?')).toBeUndefined();
        expect(root().querySelector('.rec-grid')).toBeNull();
        expect(card('This month')).toBeDefined();
      }
      chip('Review').click();
      fixture.detectChanges();
      expect(card('Looks recurring?')).toBeDefined();
      expect(card('This month')).toBeUndefined();
    });

    it('still counts the suggestions on the Review chip, so they are not missed', () => {
      show(mixed());
      expect(flat(chip('Review'))).toBe('Review 1');
    });
  });

  describe('Looks recurring?', () => {
    it('shows the score out of 100 of each suggestion with a bar, and the points of each reason', () => {
      showReview([series({ id: 1, party_name: 'Test Lender One', score: 79 })]);
      const card = suggestions()[0];
      expect(flat(card.querySelector('.score'))).toBe('Score 79 of 100');
      expect(card.querySelector<HTMLElement>('.meter i')!.style.width).toBe('79%');
      expect([...card.querySelectorAll('.reasons li')].map((r) => flat(r))).toEqual([
        '+18 6 payments seen',
        '+25 Paid every month it could be seen',
        '+25 Exactly the same amount every time',
        '+20 On or just after the 5th every time',
      ]);
    });

    it('shows no score for a suggestion that has none', () => {
      showReview([series({ id: 1, score: null, reasons: [] })]);
      expect(suggestions()[0].querySelector('.score')).toBeNull();
    });

    it('counts what waits in a pill, and says none when nothing does', () => {
      showReview([emi(), series({ id: 2, party_name: 'Test Lender Two' })]);
      expect(flat(card('Looks recurring?').querySelector('.pill'))).toBe('2 to review');
    });

    it('says no suggestion is waiting, and how new ones come', () => {
      showReview([rent()]);
      expect(flat(card('Looks recurring?').querySelector('.pill'))).toBe('None to review');
      expect(flat(card('Looks recurring?'))).toContain('No suggestions waiting. New ones appear after you import statements.');
    });

    it('shows the payee, how often, the amount and what was seen', () => {
      showReview([emi()]);
      expect(flat(suggestion('Test Lender One').querySelector('p'))).toBe(
        'Monthly, 5th · ' + formatInr(1_250_000) + ' · 6 payments · Test Account One',
      );
    });

    it('says money in for a credit, and one payment in the singular', () => {
      showReview([series({ direction: 'credit', occurrences: 1 })]);
      expect(flat(suggestion('Test Lender One').querySelector('p'))).toContain('1 payment · Test Account One · money in');
    });

    it('says every week with no day, and the day varies when there is none', () => {
      showReview([series({ id: 1, party_name: 'Test Weekly', cadence: 'weekly', due_day: null }), series({ id: 2, party_name: 'Test Varies', due_day: null })]);
      expect(flat(suggestion('Test Weekly').querySelector('p'))).toContain('Every week ·');
      expect(flat(suggestion('Test Varies').querySelector('p'))).toContain('Monthly, the day varies ·');
    });

    it('writes the day as an ordinal', () => {
      showReview([1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 31].map((n) => series({ id: n, party_name: 'Test ' + n, due_day: n })));
      const words = suggestions().map((r) => flat(r.querySelector('p')).split(' · ')[0]);
      expect(words).toEqual([
        'Monthly, 1st', 'Monthly, 2nd', 'Monthly, 3rd', 'Monthly, 4th', 'Monthly, 11th', 'Monthly, 12th',
        'Monthly, 13th', 'Monthly, 21st', 'Monthly, 22nd', 'Monthly, 23rd', 'Monthly, 31st',
      ]);
    });

    it('shows drift with the amount paid and what the new amount means', () => {
      showReview([series({ drift_paise: 50_000, drift_date: '2026-04-10' })]);
      const t = flat(suggestion('Test Lender One'));
      expect(t).toContain('On 10 Apr 2026 it was paid ' + formatInr(1_300_000) + ' instead.');
      expect(t).toContain('it becomes its own suggestion after three payments');
    });

    it('offers Yes, recurring and Not recurring, naming the payee for a screen reader', () => {
      showReview([emi()]);
      expect(root().querySelector('button[aria-label="Yes, recurring: monthly payment to Test Lender One"]')).not.toBeNull();
      expect(root().querySelector('button[aria-label="Not recurring: monthly payment to Test Lender One"]')).not.toBeNull();
    });

    it('says from for a credit', () => {
      showReview([series({ direction: 'credit' })]);
      expect(root().querySelector('button[aria-label="Yes, recurring: monthly payment from Test Lender One"]')).not.toBeNull();
    });

    it('confirms: the series leaves the questions, is listed with its payments and a note says what it does', () => {
      showReview([emi()]);
      buttonIn(suggestion('Test Lender One'), 'Yes, recurring')!.click();
      const req = http.expectOne('/api/recurring/1/confirm');
      expect(req.request.method).toBe('POST');
      req.flush({ ...emi(), status: 'confirmed' });
      http.match('/api/waiting').forEach((r) => r.flush({}));
      fixture.detectChanges();
      expect(bar().current()?.text).toBe('Confirmed. New payments that fit join it.');
      expect(suggestions().length).toBe(0);
      toAll();
      expect(payments().map((p) => flat(p.querySelector('.pn')))).toEqual(['Test Lender One']);
    });

    it('turns it down: it leaves the questions, is kept under Turned down and will not come again', () => {
      showReview([emi()]);
      buttonIn(suggestion('Test Lender One'), 'Not recurring')!.click();
      http.expectOne('/api/recurring/1/dismiss').flush({ ...emi(), status: 'dismissed', next_due: null });
      http.match('/api/waiting').forEach((r) => r.flush({}));
      fixture.detectChanges();
      expect(bar().current()?.text).toBe('Not recurring. It will not be suggested again. You can bring it back from Turned down.');
      expect(suggestions().length).toBe(0);
      toAll();
      expect(flat(root().querySelector('details.fold summary'))).toBe('Turned down · 1');
    });

    it('disables the buttons while a decision is out, so it cannot be sent twice', () => {
      showReview([emi(), series({ id: 2, party_name: 'Test Lender Two' })]);
      buttonIn(suggestion('Test Lender One'), 'Yes, recurring')!.click();
      fixture.detectChanges();
      expect(buttonIn(suggestion('Test Lender Two'), 'Yes, recurring')!.disabled).toBe(true);
      http.expectOne('/api/recurring/1/confirm').flush({ ...emi(), status: 'confirmed' });
      http.match('/api/waiting').forEach((r) => r.flush({}));
      fixture.detectChanges();
      expect(buttonIn(suggestion('Test Lender Two'), 'Yes, recurring')!.disabled).toBe(false);
    });

    it('shows a refusal on its own row and keeps the series where it was', () => {
      showReview([emi(), series({ id: 2, party_name: 'Test Lender Two' })]);
      buttonIn(suggestion('Test Lender One'), 'Not recurring')!.click();
      http.expectOne('/api/recurring/1/dismiss').flush('boom', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(flat(suggestion('Test Lender One').querySelector('[role="alert"]'))).toBe('That did not work. Try again.');
      expect(suggestion('Test Lender Two').querySelector('[role="alert"]')).toBeNull();
      expect(suggestions().length).toBe(2);
      expect(buttonIn(suggestion('Test Lender One'), 'Not recurring')!.disabled).toBe(false);
    });

    it('reloads the list when the series no longer exists', () => {
      showReview([emi()]);
      buttonIn(suggestion('Test Lender One'), 'Yes, recurring')!.click();
      http
        .expectOne('/api/recurring/1/confirm')
        .flush({ detail: { code: 'unknown_series', message: 'That recurring payment no longer exists.' } }, { status: 404, statusText: 'Not Found' });
      fixture.detectChanges();
      expect(flat(suggestion('Test Lender One').querySelector('[role="alert"]'))).toBe('That recurring payment no longer exists.');
      http.expectOne('/api/recurring').flush({ items: [] });
      fixture.detectChanges();
      expect(text()).toContain('No recurring payments yet');
    });
  });

  describe('Your recurring payments', () => {
    it('lists each confirmed payment with how often, what was seen, the next date and its amount', () => {
      show([rent(), series({ id: 5, party_name: 'Test Insurer', status: 'confirmed', cadence: 'quarterly', due_day: 18, next_due: '2026-12-18', expected_amount_paise: 720_000 })]);
      expect(flat(card('Your recurring payments').querySelector('.meta'))).toBe('2 confirmed');
      expect(flat(payment('Test Insurer').querySelector('.s'))).toBe('Every 3 months, 18th · 6 payments · Test Account One · next 18 Dec');
      expect(flat(payment('Test Insurer').querySelector('app-money'))).toBe(formatInr(720_000));
    });

    it('calls a next date a guess when the day varies', () => {
      show([rent()]);
      expect(flat(payment('Test Landlord').querySelector('.s'))).toContain('Monthly, the day varies · 6 payments · Test Account One · next about 10 May');
    });

    it('says a weekly payment needs no day, and its date is not a guess', () => {
      show([series({ status: 'confirmed', cadence: 'weekly', due_day: null, next_due: '2026-05-04' })]);
      expect(flat(payments()[0].querySelector('.s'))).toContain('Every week · 6 payments · Test Account One · next 04 May');
    });

    it('says how many payments were missed, and drift, in words', () => {
      show([series({ status: 'confirmed', missed: 2, drift_paise: -50_000, drift_date: '2026-04-10' })]);
      expect(flat(payments()[0].querySelector('app-badge'))).toBe('2 missed');
      expect(flat(payments()[0].querySelector('.s'))).toContain('Last paid ' + formatInr(50_000) + ' less than expected');
    });

    it('shows money in in green, with no sign of money out', () => {
      show([series({ status: 'confirmed', direction: 'credit' })]);
      expect(payments()[0].querySelector('app-money')?.getAttribute('data-tone')).toBe('income');
    });

    it('says nothing of a next date when an undone import left no payments', () => {
      show([series({ status: 'confirmed', next_due: null, first_date: null, last_date: null, occurrences: 0 })]);
      expect(flat(payments()[0].querySelector('.s'))).toBe('Monthly, 5th · 0 payments · Test Account One');
    });

    it('says nothing is confirmed yet, and how it gets here', () => {
      show([emi()]);
      expect(flat(card('Your recurring payments'))).toContain('Nothing confirmed here yet. Say yes to a suggestion under Review and it is listed with its next date.');
    });

    it('takes a payment back with Not recurring', () => {
      show([rent()]);
      buttonIn(payment('Test Landlord'), 'Not recurring')!.click();
      http.expectOne('/api/recurring/2/dismiss').flush({ ...rent(), status: 'dismissed', next_due: null });
      http.match('/api/waiting').forEach((r) => r.flush({}));
      fixture.detectChanges();
      expect(payments().length).toBe(0);
      expect(flat(root().querySelector('details.fold summary'))).toBe('Turned down · 1');
    });

    it('brings a turned down payment back with Yes, recurring', () => {
      show([old()]);
      const summary = root().querySelector('details.fold summary')!;
      expect(flat(summary)).toBe('Turned down · 1');
      expect(root().querySelector('details.fold')?.hasAttribute('open')).toBe(false);
      buttonIn(root().querySelector('details.fold')!, 'Yes, recurring')!.click();
      http.expectOne('/api/recurring/3/confirm').flush({ ...old(), status: 'confirmed', next_due: '2026-05-05' });
      http.match('/api/waiting').forEach((r) => r.flush({}));
      fixture.detectChanges();
      expect(bar().current()?.text).toBe('Confirmed.');
      expect(payments().map((p) => flat(p.querySelector('.pn')))).toEqual(['Test Gym']);
      expect(root().querySelector('details.fold')).toBeNull();
    });

    it('shows a refusal on its own row', () => {
      show([rent()]);
      buttonIn(payment('Test Landlord'), 'Not recurring')!.click();
      http.expectOne('/api/recurring/2/dismiss').flush('boom', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(flat(payment('Test Landlord').querySelector('[role="alert"]'))).toBe('That did not work. Try again.');
    });
  });

  describe('this month', () => {
    const at = (...pairs: [string, Occurrence['state']][]): Occurrence[] =>
      pairs.map(([date, state]) => ({ date, state }));
    const monthSeries = () => [
      series({
        id: 1, party_name: 'Test Landlord', status: 'confirmed', expected_amount_paise: 1_400_000,
        expected: at(['2026-10-05', 'paid'], ['2026-11-05', 'upcoming']),
      }),
      series({
        id: 2, party_name: 'Test Gym', status: 'confirmed', expected_amount_paise: 150_000,
        expected: at(['2026-09-15', 'paid'], ['2026-10-15', 'missed'], ['2026-11-15', 'upcoming']),
      }),
      series({
        id: 3, party_name: 'Test Phone', status: 'confirmed', expected_amount_paise: 59_900,
        account_name: 'Test Account Two',
        expected: at(['2026-09-12', 'paid'], ['2026-10-12', 'no_statement'], ['2026-11-12', 'upcoming']),
      }),
      series({
        id: 4, party_name: 'Test Broadband', status: 'confirmed', expected_amount_paise: 110_000,
        expected: at(['2026-09-27', 'paid'], ['2026-10-27', 'due'], ['2026-11-27', 'upcoming']),
      }),
      series({
        id: 5, party_name: 'Test Video', status: 'confirmed', expected_amount_paise: 64_900,
        expected: at(['2026-09-30', 'paid'], ['2026-10-31', 'upcoming']),
      }),
      series({
        id: 6, party_name: 'Test Employer', direction: 'credit', status: 'confirmed', expected_amount_paise: 9_200_000,
        expected: at(['2026-10-01', 'paid'], ['2026-11-01', 'upcoming']),
      }),
    ];
    const month = () => card('This month');
    const entries = () => [...month().querySelectorAll('.tl > li')];
    const items = () => entries().filter((e) => e.classList.contains('ti'));
    const item = (name: string) => items().find((e) => flat(e.querySelector('.rt')) === name)!;
    const figure = (label: string) =>
      [...root().querySelectorAll('.strip > div')].find((d) => flat(d.querySelector('.kl')) === label)!;

    it('has no figures before there is a confirmed series, and says how dates come', () => {
      show([series()]);
      expect(root().querySelector('.strip')).toBeNull();
      expect(flat(month())).toContain('Say yes to a suggestion under Review and its payments are dated here.');
    });

    it('lists this month by date with a Today line between what has passed and what is still to come', () => {
      show(monthSeries());
      expect(flat(month().querySelector('.meta'))).toBe('by date');
      expect(entries().map((e) => (e.classList.contains('today') ? 'TODAY' : flat(e.querySelector('.rt'))))).toEqual([
        'Test Employer', 'Test Landlord', 'Test Phone', 'Test Gym', 'Test Broadband', 'TODAY', 'Test Video',
      ]);
      expect(flat(month().querySelector('.today'))).toBe('Today · 27 Oct');
      expect(month().querySelector('.today')!.getAttribute('aria-label')).toBe('Today, 27 October');
    });

    it('marks each date with a tick, a cross, a question mark or a dot, and says the state in words too', () => {
      show(monthSeries());
      const mark = (n: string) => item(n).querySelector('.mark');
      expect(mark('Test Landlord')?.querySelector('app-icon')).not.toBeNull();
      expect(mark('Test Gym')?.querySelector('app-icon')).not.toBeNull();
      expect(mark('Test Phone')?.querySelector('app-icon')).not.toBeNull();
      expect(mark('Test Broadband')?.querySelector('.dot')).not.toBeNull();
      expect(mark('Test Video')?.querySelector('.dot')).not.toBeNull();
      const word = (n: string) => flat(item(n).querySelector('app-badge'));
      expect(word('Test Landlord')).toBe('Paid');
      expect(word('Test Employer')).toBe('Received');
      expect(word('Test Broadband')).toBe('Due');
      expect(word('Test Video')).toBe('Upcoming');
      expect(word('Test Gym')).toBe('Missed');
      expect(word('Test Phone')).toBe('No statement');
    });

    it('tells Missed from No statement in its own words and in a different tone', () => {
      show(monthSeries());
      expect(flat(item('Test Gym'))).toContain('Test Account One’s statements cover this date and it is not there');
      expect(flat(item('Test Phone'))).toContain('No statement covers this date in Test Account Two');
      expect(item('Test Gym').querySelector('app-badge')!.getAttribute('data-tone')).toBe('expense');
      expect(item('Test Phone').querySelector('app-badge')!.getAttribute('data-tone')).toBe('neutral');
    });

    it('leads with what goes out this month, and counts each state beside it', () => {
      show(monthSeries());
      const out = 1_400_000 + 150_000 + 59_900 + 110_000 + 64_900;
      const parts = (label: string) => [...figure(label).children].map((c) => flat(c));
      expect(parts('Due in October')).toEqual(['Due in October', formatInr(out), '5 payments out · money in not included']);
      expect(parts('Paid')).toEqual(['Paid', '1', formatInr(1_400_000)]);
      expect(parts('Due')).toEqual(['Due', '1', formatInr(110_000)]);
      expect(parts('Missed')).toEqual(['Missed', '1', formatInr(150_000)]);
      expect(parts('Upcoming')).toEqual(['Upcoming', '1', formatInr(64_900)]);
      expect(parts('No statement')).toEqual(['No statement', '1', formatInr(59_900)]);
    });

    it('has no heading or switch in the figures card, and no table', () => {
      show(monthSeries());
      const strip = root().querySelector('.strip')!.closest('section')!;
      expect(strip.querySelector('h2')).toBeNull();
      expect(root().querySelector('.views')).toBeNull();
      expect(root().querySelector('table')).toBeNull();
    });

    it('follows the chips for the dates, and keeps the figures whole', () => {
      show(monthSeries());
      chip('Income').click();
      fixture.detectChanges();
      expect(items().map((e) => flat(e.querySelector('.rt')))).toEqual(['Test Employer']);
      expect(flat(figure('Due in October').querySelector('.kd'))).toBe('5 payments out · money in not included');
      chip('Spends').click();
      fixture.detectChanges();
      expect(items().length).toBe(5);
    });

    it('says so when nothing is expected this month', () => {
      show([series({ status: 'confirmed', expected: at(['2026-09-05', 'paid'], ['2026-11-05', 'upcoming']) })]);
      expect(flat(month())).toContain('Nothing is expected this month.');
    });
  });

  describe('when there are more than one page', () => {
    const partial = () => root().querySelector<HTMLElement>('[data-testid="partial"]');
    const more = () => [...partial()!.querySelectorAll('button')].find((b) => flat(b) === 'Show more')!;

    it('says how many are shown of all, and asks for the next page on a click', () => {
      http.expectOne('/api/recurring').flush({ items: [series({ id: 1 }), series({ id: 2 })], total: 4 });
      fixture.detectChanges();
      expect(flat(partial())).toContain('Showing 2 of 4.');

      more().click();
      fixture.detectChanges();
      expect(more().disabled).toBe(true);
      http.expectOne('/api/recurring?offset=2').flush({ items: [series({ id: 3 }), series({ id: 4 })], total: 4 });
      fixture.detectChanges();
      expect(partial()).toBeNull();
    });

    it('says so when a page could not be fetched', () => {
      http.expectOne('/api/recurring').flush({ items: [series({ id: 1 })], total: 2 });
      fixture.detectChanges();
      more().click();
      http.expectOne('/api/recurring?offset=1').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(flat(partial())).toContain('Could not load more. Try again.');
      expect(more().disabled).toBe(false);
    });

    it('shows no bar when the one page holds them all', () => {
      http.expectOne('/api/recurring').flush({ items: [series({ id: 1 })], total: 1 });
      fixture.detectChanges();
      expect(partial()).toBeNull();
    });
  });
});
