import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Snackbar } from '../../shared/snackbar';
import { ownUpiId } from '../../testing/transfer-fixture';
import { OwnUpiIds } from './own-upi-ids';

const LIST = '/api/transfers/own-upi-ids';
const ANSWER = '/api/transfers/own-upi-ids/answer';

describe('Own UPI IDs on the Accounts page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<OwnUpiIds>;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(OwnUpiIds);
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ').trim() ?? '';
  const cards = () => [...root().querySelectorAll<HTMLElement>('.suggestion')];
  const button = (label: string, card = 0) =>
    [...cards()[card].querySelectorAll('button')].find((b) => b.textContent?.trim() === label)!;
  const bar = () => TestBed.inject(Snackbar);

  function show(items = [ownUpiId()]) {
    http.expectOne(LIST).flush({ items });
    fixture.detectChanges();
  }

  describe('the list', () => {
    it('asks the API once, and shows nothing while there is nothing to ask', () => {
      show([]);
      expect(root().querySelector('section')).toBeNull();
      expect(text()).toBe('');
    });

    it('asks for each UPI ID by name, with the transfers it was seen on and the payee that holds it', () => {
      show([
        ownUpiId(),
        ownUpiId({
          alias_id: 22,
          vpa: 'second@testbank',
          payee_name: 'Test Wallet',
          transfers: 1,
          last_date: '2026-01-05',
        }),
      ]);
      expect(root().querySelector('h2')?.textContent).toContain('Is this your own UPI ID?');
      expect(cards().length).toBe(2);
      const words = (card: number) => cards()[card].textContent?.replace(/\s+/g, ' ');
      expect(words(0)).toContain('Is test.user@testbank your own UPI ID?');
      expect(words(0)).toContain('2 transfers between your accounts, the last on 12 Mar 2026');
      expect(words(0)).toContain('held by the payee Test User');
      expect(words(1)).toContain('1 transfer between your accounts, the last on 05 Jan 2026');
    });

    it('says how many are waiting in the closed heading', () => {
      show([ownUpiId(), ownUpiId({ alias_id: 22, vpa: 'second@testbank' })]);
      expect(root().querySelector('summary')?.textContent?.replace(/\s+/g, ' ')).toContain(
        '2 UPI IDs to confirm',
      );
    });

    it('says what a yes and a no do, and that nothing is linked by itself', () => {
      show();
      const note = cards()[0].textContent?.replace(/\s+/g, ' ') ?? '';
      expect(note).toContain('count it as a sign');
      expect(note).toContain('Nothing is linked without your say-so');
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne(LIST).flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain(
        'Could not load your UPI IDs',
      );
      [...root().querySelectorAll('button')]
        .find((b) => b.textContent?.trim() === 'Retry')!
        .click();
      show([ownUpiId()]);
      expect(cards().length).toBe(1);
      expect(root().querySelector('[role="alert"]')).toBeNull();
    });
  });

  describe('yes', () => {
    it('sends the answer, takes the card away and says so with an Undo', () => {
      show([ownUpiId(), ownUpiId({ alias_id: 22, vpa: 'second@testbank' })]);
      button('Yes, it’s mine').click();
      const req = http.expectOne(ANSWER);
      expect(req.request.body).toEqual({ alias_id: 21, answer: 'yes' });
      req.flush({ save_id: 9 });
      fixture.detectChanges();
      expect(cards().length).toBe(1);
      expect(cards()[0].textContent).toContain('second@testbank');
      expect(bar().current()?.text).toBe('test.user@testbank is now one of your own UPI IDs.');
      expect(bar().current()?.undo).toBeDefined();
    });

    it('undoes the yes, and then asks about that UPI ID again', () => {
      show();
      button('Yes, it’s mine').click();
      http.expectOne(ANSWER).flush({ save_id: 9 });
      fixture.detectChanges();
      expect(cards().length).toBe(0);

      bar().undo();
      http.expectOne({ method: 'POST', url: '/api/people/links/9/undo' }).flush({ undone: true });
      http.expectOne('/api/parties').flush({ items: [] });
      http.expectOne(LIST).flush({ items: [ownUpiId()] });
      fixture.detectChanges();
      expect(cards().length).toBe(1);
      expect(bar().current()?.text).toBe('Undone. test.user@testbank is not marked as yours.');
    });

    it('keeps the card and says why when the undo is refused', () => {
      show();
      button('Yes, it’s mine').click();
      http.expectOne(ANSWER).flush({ save_id: 9 });
      bar().undo();
      http
        .expectOne('/api/people/links/9/undo')
        .flush(
          { detail: { code: 'x', message: 'That save is already undone.' } },
          { status: 409, statusText: 'Conflict' },
        );
      expect(bar().current()?.text).toBe('That save is already undone.');
    });
  });

  describe('no', () => {
    it('sends the answer, takes the card away and promises not to ask again, with no Undo', () => {
      show();
      button('No, it isn’t mine').click();
      const req = http.expectOne(ANSWER);
      expect(req.request.body).toEqual({ alias_id: 21, answer: 'no' });
      req.flush({ save_id: null });
      fixture.detectChanges();
      expect(cards().length).toBe(0);
      expect(bar().current()?.text).toBe('test.user@testbank will not be asked about again.');
      expect(bar().current()?.undo).toBeUndefined();
    });
  });

  describe('while it is being saved, and when it fails', () => {
    it('disables both buttons of that card until the answer comes back', () => {
      show([ownUpiId(), ownUpiId({ alias_id: 22, vpa: 'second@testbank' })]);
      button('Yes, it’s mine').click();
      fixture.detectChanges();
      expect(button('Yes, it’s mine').disabled).toBe(true);
      expect(button('No, it isn’t mine').disabled).toBe(true);
      // the other card is waiting for this one, so one answer is in flight at a time
      expect(button('Yes, it’s mine', 1).disabled).toBe(true);
      http.expectOne(ANSWER).flush({ save_id: 9 });
    });

    it('keeps the card, shows the server’s reason beside it and lets the user try again', () => {
      show();
      button('No, it isn’t mine').click();
      http
        .expectOne(ANSWER)
        .flush(
          {
            detail: { code: 'not_offered', message: 'That UPI ID is not on the list. Reload it.' },
          },
          { status: 409, statusText: 'Conflict' },
        );
      fixture.detectChanges();
      expect(cards().length).toBe(1);
      expect(cards()[0].querySelector('[role="alert"]')?.textContent).toContain(
        'That UPI ID is not on the list. Reload it.',
      );
      expect(button('No, it isn’t mine').disabled).toBe(false);
      expect(bar().current()).toBeNull();
    });

    it('gives a general reason when the server gave none', () => {
      show();
      button('Yes, it’s mine').click();
      http.expectOne(ANSWER).flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(cards()[0].querySelector('[role="alert"]')?.textContent).toContain(
        'Could not save that. Try again.',
      );
    });

    it('names the UPI ID to a screen reader on each button', () => {
      show();
      expect(button('Yes, it’s mine').getAttribute('aria-describedby')).toBe('own-upi-21');
      expect(root().querySelector('#own-upi-21')?.textContent).toContain('test.user@testbank');
    });
  });
});
