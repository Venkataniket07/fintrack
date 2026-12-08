import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, Injector } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { AccountsService } from './accounts.service';
import { authInterceptor } from './auth.interceptor';
import { CategoriesService } from './categories.service';
import { ReloginService } from './relogin';
import { SESSION_CHANNEL } from './session-sync';
import { FRAME_CONFIG } from './shared/dialog-frame';
import { TxDetail } from './shared/tx-detail/tx-detail';
import { account } from './testing/account-fixture';
import { buttonIn, tick, type } from './testing/dialog-helpers';
import { FakeSessionChannel } from './testing/session-channel';
import { category, txn } from './testing/transaction-fixture';
import { TransactionsService } from './transactions.service';

@Component({
  template: '<h2 tabindex="-1">Earlier</h2><input id="earlier" /><button>Other</button>',
})
class Earlier {}

const live = {
  password_set: true,
  logged_in: true,
  idle_seconds_left: 1800,
  session_seconds_left: 40000,
};

// The login box opens over whatever is on screen when the session ends. These pin where the person and what they
// typed are afterwards: modal containment holds, and nothing typed is lost.
describe('The login box over an open dialog or pane', () => {
  let http: HttpTestingController;
  let relogin: ReloginService;
  let main: HTMLElement;

  const containers = () => [...document.querySelectorAll<HTMLElement>('.cdk-dialog-container')];
  const loginBox = () => document.querySelector<HTMLElement>('app-relogin-dialog');
  const logIn = () => {
    document.querySelector<HTMLInputElement>('#relogin-password')!.value = 'correct horse';
    buttonIn(document.body, 'Log in')!.click();
    http.expectOne('/api/auth/login').flush(live);
    tick();
  };
  const inside = (container: HTMLElement) => container.contains(document.activeElement);

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: new FakeSessionChannel() },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    relogin = TestBed.inject(ReloginService);
    main = document.createElement('main');
    main.id = 'main';
    main.tabIndex = -1;
    document.body.append(main);
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    main.remove();
    http.verify();
  });

  function openEarlier() {
    TestBed.inject(Dialog).open(Earlier, { ...FRAME_CONFIG, injector: TestBed.inject(Injector) });
    tick();
    return document.getElementById('earlier') as HTMLInputElement;
  }

  describe('over a modal dialog', () => {
    it('opens above it, holds focus and is itself modal, then gives focus back to the field it was in', () => {
      const field = openEarlier();
      field.focus();
      field.value = 'typed before';
      relogin.ask().subscribe();
      tick();
      const [under, over] = containers();
      expect(over.contains(loginBox())).toBe(true);
      expect(inside(over)).toBe(true);
      expect(document.activeElement?.id).toBe('relogin-password');
      // The CDK default is not modal; without it a screen reader can read the dialog left behind.
      expect(over.getAttribute('aria-modal')).toBe('true');

      logIn();
      expect(loginBox()).toBeNull();
      expect(containers()).toEqual([under]);
      expect(document.activeElement).toBe(field);
      expect(field.value).toBe('typed before');
    });

    it('keeps focus in the earlier dialog, not on the page behind it, when focus had been left on the body', () => {
      const field = openEarlier();
      field.focus();
      field.blur(); // a click on dead space in a dialog does this
      expect(document.activeElement).toBe(document.body);
      relogin.ask().subscribe();
      tick();
      logIn();
      expect(loginBox()).toBeNull();
      expect(document.activeElement).not.toBe(main);
      expect(inside(containers()[0])).toBe(true);
    });

    it('stays open when the Back button is pressed, because the page is still held under it', () => {
      relogin.ask().subscribe();
      tick();
      window.dispatchEvent(new PopStateEvent('popstate'));
      tick();
      expect(loginBox()).not.toBeNull();
      expect(relogin.isOpen()).toBe(true);
    });

    it('still puts focus on main over a page with no dialog under it, when focus had been left on the body', () => {
      relogin.ask().subscribe();
      tick();
      document.body.focus();
      (document.activeElement as HTMLElement).blur();
      logIn();
      expect(document.activeElement).toBe(main);
    });
  });

  describe('over the transaction details beside the list', () => {
    it('puts focus back in the details, not on main, when it had left the note box', () => {
      const pane = document.createElement('aside');
      pane.setAttribute('data-focus-owner', '');
      pane.innerHTML = '<h2 tabindex="-1">Details</h2><textarea id="pane-note"></textarea>';
      document.body.append(pane);
      try {
        const note = pane.querySelector('textarea')!;
        note.focus();
        note.blur(); // the box is disabled while a save is on its way, which drops focus
        relogin.ask().subscribe();
        tick();
        logIn();
        expect(document.activeElement).toBe(pane.querySelector('h2'));
      } finally {
        pane.remove();
      }
    });
  });

  describe('with an unsaved note in the details dialog', () => {
    beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }));
    afterEach(() => vi.useRealTimers());

    it('keeps the typed note through the login, and sends it once, only on Retry', () => {
      const row = txn({ id: 1 });
      TestBed.inject(TransactionsService).items.set([row]);
      TestBed.inject(AccountsService).accounts.set([account()]);
      TestBed.inject(CategoriesService).categories.set([category()]);
      TestBed.inject(Dialog).open(TxDetail, {
        data: { row, changed: () => undefined, reload: () => undefined },
        injector: TestBed.inject(Injector),
        ...FRAME_CONFIG,
      });
      http.expectOne('/api/people').flush({ items: [] });
      http.expectOne('/api/people/row-suggestions/1').flush({ items: [] });
      tick();

      const noteBox = () => document.querySelector<HTMLTextAreaElement>('#d-note-text')!;
      noteBox().focus();
      type(noteBox(), 'Test note text');
      vi.advanceTimersByTime(800);
      http
        .expectOne('/api/transactions/1')
        .flush({ detail: 'Log in first.' }, { status: 401, statusText: 'Unauthorized' });
      tick();
      // The interceptor opened the box; the note and its Retry are still in the dialog under it.
      expect(loginBox()).not.toBeNull();
      expect(noteBox().value).toBe('Test note text');

      logIn();
      expect(loginBox()).toBeNull();
      const [details] = containers();
      expect(noteBox().value).toBe('Test note text');
      expect(inside(details)).toBe(true);
      expect(document.activeElement).not.toBe(main);
      http.expectNone('/api/transactions/1');

      buttonIn(details, 'Retry')!.click();
      tick();
      const again = http.expectOne('/api/transactions/1');
      expect(again.request.body).toEqual({ note: 'Test note text' });
      again.flush(txn({ id: 1, note: 'Test note text' }));
    });
  });
});
