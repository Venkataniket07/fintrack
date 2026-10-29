import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { AuthService } from '../../auth.service';
import { SESSION_CHANNEL } from '../../session-sync';
import { FakeSessionChannel } from '../../testing/session-channel';
import { RecoveryCodeForm } from './recovery-code';

const CODE = 'ABCDE-FGHJK-LMNPQ-RSTUV-WXYZ2';

describe('Recovery code on the Settings page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<RecoveryCodeForm>;
  const url = '/api/settings/recovery';
  const unauthorized = { status: 401, statusText: 'Unauthorized' };
  const forbidden = { status: 403, statusText: 'Forbidden' };
  const noContent = { status: 204, statusText: 'No Content' };

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: new FakeSessionChannel() },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthService).status.set({ password_set: true, logged_in: true });
    fixture = TestBed.createComponent(RecoveryCodeForm);
    fixture.detectChanges();
  });

  afterEach(() => {
    http.verify();
    vi.useRealTimers();
    localStorage.clear();
    sessionStorage.clear();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ').trim() ?? '';
  const password = () => root().querySelector('#recovery-password') as HTMLInputElement | null;
  const button = (label: string) =>
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label) as
      HTMLButtonElement | undefined;
  const alert = () =>
    root().querySelector('[role="alert"]')?.textContent?.replace(/\s+/g, ' ').trim();
  const shownCode = () => root().querySelector('#recovery-code')?.textContent?.trim();

  function load(
    state: { on: boolean; created_at: string | null } = { on: false, created_at: null },
  ) {
    http.expectOne(url).flush(state);
    fixture.detectChanges();
  }

  function turnOn(pw = 'the password') {
    password()!.value = pw;
    button('Turn on and show code')!.click();
    fixture.detectChanges();
  }

  // The code arrives, then the page reads the state again for the date it was made.
  function codeArrives(req: ReturnType<HttpTestingController['expectOne']>) {
    req.flush({ code: CODE });
    http.expectOne(url).flush({ on: true, created_at: '2026-10-29T10:00:00+00:00' });
    fixture.detectChanges();
  }

  function turnedOn() {
    load();
    turnOn();
    codeArrives(http.expectOne(url));
  }

  it('asks the API whether the code is on when it opens, and shows nothing to act on until it answers', () => {
    expect(text()).toContain('Loading');
    expect(password()).toBeNull();
    load();
    expect(password()).not.toBeNull();
  });

  it('says so when the state cannot be read, and Retry reads it again', () => {
    http.expectOne(url).flush('down', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    expect(alert()).toContain('Could not read the recovery code setting');
    (root().querySelector('[role="alert"] button') as HTMLButtonElement).click();
    load();
    expect(password()).not.toBeNull();
  });

  describe('while it is off', () => {
    it('says it is off, states the risk, and asks for the current password', () => {
      load();
      expect(text()).toContain('Off');
      expect(text()).toContain('Anyone who finds it can take over your data.');
      expect(text()).toContain('Store it offline.');
      expect(text()).toContain('Using it ends every login');
      expect(root().querySelector('label[for="recovery-password"]')?.textContent?.trim()).toBe(
        'Current password',
      );
      expect(password()!.type).toBe('password');
      expect(password()!.autocomplete).toBe('current-password');
      expect(button('Turn on and show code')).toBeDefined();
      expect(button('Turn off')).toBeUndefined();
    });

    it('does not ask the API without a password', () => {
      load();
      turnOn('');
      expect(alert()).toBe('Enter your current password.');
      http.expectNone(url);
    });

    it('sends the password, then shows the code once, in groups, with the reminder', () => {
      load();
      turnOn('the password');
      const req = http.expectOne(url);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ password: 'the password' });
      codeArrives(req);
      expect(shownCode()).toBe(CODE);
      expect(text()).toContain('This code is shown once');
      expect(password()).toBeNull();
      expect(button('Turn on and show code')).toBeUndefined();
    });

    it('hides the code for good when you say it is stored, and then shows the code as on', () => {
      turnedOn();
      button('I have stored it')!.click();
      fixture.detectChanges();
      expect(shownCode()).toBeUndefined();
      expect(root().innerHTML).not.toContain(CODE);
      expect(text()).toContain('On');
      expect(text()).toContain('Made on 29 Oct 2026.');
      expect(button('Turn off')).toBeDefined();
    });

    it('keeps the code out of browser storage', () => {
      turnedOn();
      const stored = JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage });
      expect(stored).not.toContain('ABCDE');
    });

    it('says the password is wrong and lets you retype it, with no Retry button', () => {
      load();
      turnOn('wrong one');
      http.expectOne(url).flush({ detail: 'Wrong password.' }, forbidden);
      fixture.detectChanges();
      expect(alert()).toBe('Wrong password.');
      expect(password()!.value).toBe('');
      expect(root().querySelector('[role="alert"] button')).toBeNull();
      expect(button('Turn on and show code')!.disabled).toBe(false);
    });

    it('blocks another try for the wait the API asks for, then allows it', () => {
      vi.useFakeTimers();
      load();
      turnOn('wrong one');
      http
        .expectOne(url)
        .flush(
          { detail: 'Wrong password. Too many attempts: try again in 30 seconds.' },
          { ...forbidden, headers: { 'Retry-After': '30' } },
        );
      fixture.detectChanges();
      expect(button('Turn on and show code')!.disabled).toBe(true);
      vi.advanceTimersByTime(30_000);
      fixture.detectChanges();
      expect(button('Turn on and show code')!.disabled).toBe(false);
    });

    it('shows a lockout that is already running', () => {
      load();
      turnOn();
      http
        .expectOne(url)
        .flush(
          { detail: 'Too many attempts. Try again in 30 seconds.' },
          { status: 429, statusText: 'Too Many Requests', headers: { 'Retry-After': '30' } },
        );
      fixture.detectChanges();
      expect(alert()).toBe('Too many attempts. Try again in 30 seconds.');
      expect(button('Turn on and show code')!.disabled).toBe(true);
    });

    it('says Not saved when the session ended, keeps the typed password and sends it once more on Retry', () => {
      load();
      turnOn('the password');
      http.expectOne(url).flush({ detail: 'Log in to continue.' }, unauthorized);
      fixture.detectChanges();
      expect(alert()).toBe('Not saved · Retry');
      expect(password()!.value).toBe('the password');
      http.expectNone(url);
      (root().querySelector('[role="alert"] button') as HTMLButtonElement).click();
      fixture.detectChanges();
      const again = http.expectOne(url);
      expect(again.request.body).toEqual({ password: 'the password' });
      codeArrives(again);
      expect(shownCode()).toBe(CODE);
    });

    it('says so when the API cannot be reached', () => {
      load();
      turnOn();
      http.expectOne(url).error(new ProgressEvent('error'), { status: 0 });
      fixture.detectChanges();
      expect(alert()).toContain('Could not reach the local API');
    });
  });

  describe('while it is on', () => {
    const on = { on: true, created_at: '2026-10-29T10:00:00+00:00' };

    it('says since when, and offers Turn off but no password and no code', () => {
      load(on);
      expect(text()).toContain('On');
      expect(text()).toContain('Made on 29 Oct 2026.');
      expect(text()).toContain('It cannot be shown again.');
      expect(button('Turn off')).toBeDefined();
      expect(password()).toBeNull();
      expect(shownCode()).toBeUndefined();
    });

    it('turns it off with no password, and goes back to the off state', () => {
      load(on);
      button('Turn off')!.click();
      fixture.detectChanges();
      const req = http.expectOne(url);
      expect(req.request.method).toBe('DELETE');
      req.flush(null, noContent);
      fixture.detectChanges();
      expect(text()).toContain('Off');
      expect(password()).not.toBeNull();
      expect(button('Turn off')).toBeUndefined();
    });

    it('says Not saved when the session ended, and Retry sends the same request once more', () => {
      load(on);
      button('Turn off')!.click();
      fixture.detectChanges();
      http.expectOne(url).flush({ detail: 'Log in to continue.' }, unauthorized);
      fixture.detectChanges();
      expect(alert()).toBe('Not saved · Retry');
      expect(button('Turn off')).toBeDefined();
      http.expectNone(url);
      (root().querySelector('[role="alert"] button') as HTMLButtonElement).click();
      fixture.detectChanges();
      http.expectOne(url).flush(null, noContent);
      fixture.detectChanges();
      expect(text()).toContain('Off');
    });

    it('stays on and says so when turning it off fails', () => {
      load(on);
      button('Turn off')!.click();
      fixture.detectChanges();
      http.expectOne(url).error(new ProgressEvent('error'), { status: 0 });
      fixture.detectChanges();
      expect(alert()).toContain('Could not reach the local API');
      expect(button('Turn off')!.disabled).toBe(false);
    });
  });
});
