import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { DialogRef } from '@angular/cdk/dialog';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { AuthService } from '../../auth.service';
import { SESSION_CHANNEL } from '../../session-sync';
import { Snackbar } from '../../shared/snackbar';
import { FakeSessionChannel } from '../../testing/session-channel';
import { PasswordDialog } from './password-dialog';

describe('Change password popup', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<PasswordDialog>;
  const close = vi.fn();
  const forbidden = { status: 403, statusText: 'Forbidden' };
  const noContent = { status: 204, statusText: 'No Content' };

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: new FakeSessionChannel() },
        { provide: DialogRef, useValue: { close } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthService).status.set({ password_set: true, logged_in: true });
    fixture = TestBed.createComponent(PasswordDialog);
    fixture.detectChanges();
  });

  afterEach(() => {
    http.verify();
    vi.useRealTimers();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const field = (id: string) => root().querySelector(`#${id}`) as HTMLInputElement;
  const submitButton = () => root().querySelector('button[type="submit"]') as HTMLButtonElement;
  const alert = () => root().querySelector('[role="alert"]')?.textContent?.replace(/\s+/g, ' ').trim();

  function fill(current: string, first: string, second: string) {
    field('current-password').value = current;
    field('new-password').value = first;
    field('new-password-again').value = second;
  }

  function submit(current = 'the old one', first = 'a new password', second = first) {
    fill(current, first, second);
    submitButton().click();
    fixture.detectChanges();
  }

  it('is a popup titled Change password with a labelled field for each password and the rule', () => {
    expect(root().querySelector('#dialog-frame-title')?.textContent?.trim()).toBe('Change password');
    const labels = [...root().querySelectorAll('form label')].map((l) => l.textContent?.trim());
    expect(labels).toEqual(['Current password', 'New password', 'New password again']);
    for (const id of ['current-password', 'new-password', 'new-password-again']) {
      expect(field(id).type).toBe('password');
    }
    expect(field('new-password').getAttribute('aria-describedby')).toBe('password-rule');
    expect(root().querySelector('#password-rule')?.textContent).toContain('12 to 256 characters');
  });

  it('closes with Close and with the title bar button, sending nothing', () => {
    close.mockClear();
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Close' && !b.hasAttribute('aria-label'))!.click();
    expect(close).toHaveBeenCalledTimes(1);
    http.expectNone('/api/auth/password');
  });

  it('asks for the current password instead of sending without it', () => {
    submit('', 'a new password');
    expect(alert()).toBe('Enter your current password.');
    http.expectNone('/api/auth/password');
  });

  it('refuses a short new password without asking the API', () => {
    submit('the old one', 'short');
    expect(alert()).toBe('Use 12 to 256 characters.');
    http.expectNone('/api/auth/password');
  });

  it('refuses two new entries that differ without asking the API', () => {
    submit('the old one', 'long enough one', 'long enough two');
    expect(alert()).toBe('The two entries differ.');
    http.expectNone('/api/auth/password');
  });

  it('changes the password, closes, says so in a note and keeps you logged in', () => {
    close.mockClear();
    submit('the old one', 'a new password');
    const req = http.expectOne('/api/auth/password');
    expect(req.request.body).toEqual({ current: 'the old one', new: 'a new password' });
    req.flush(null, noContent);
    fixture.detectChanges();
    expect(close).toHaveBeenCalledTimes(1);
    expect(TestBed.inject(Snackbar).current()?.text).toBe('Password changed. Other logins have ended.');
    expect(field('current-password').value).toBe('');
    expect(field('new-password').value).toBe('');
    expect(field('new-password-again').value).toBe('');
    expect(TestBed.inject(AuthService).loggedIn()).toBe(true);
  });

  it('stays open and says nothing while the change is refused', () => {
    close.mockClear();
    submit('not the one', 'a new password');
    http.expectOne('/api/auth/password').flush({ detail: 'Wrong password.' }, forbidden);
    expect(close).not.toHaveBeenCalled();
    expect(TestBed.inject(Snackbar).current()).toBeNull();
  });

  it('shows a wrong current password, empties that field only, and does not log you out', () => {
    submit('not the one', 'a new password');
    http.expectOne('/api/auth/password').flush({ detail: 'Wrong password.' }, forbidden);
    fixture.detectChanges();
    expect(alert()).toBe('Wrong password.');
    expect(field('current-password').value).toBe('');
    expect(field('new-password').value).toBe('a new password');
    expect(TestBed.inject(AuthService).loggedIn()).toBe(true);
    expect(submitButton().disabled).toBe(false);
  });

  it('blocks another try for the wait the API asks for, then allows it', () => {
    vi.useFakeTimers();
    submit('not the one', 'a new password');
    http
      .expectOne('/api/auth/password')
      .flush(
        { detail: 'Wrong password. Too many attempts: try again in 30 seconds.' },
        { ...forbidden, headers: { 'Retry-After': '30' } },
      );
    fixture.detectChanges();
    expect(submitButton().disabled).toBe(true);
    vi.advanceTimersByTime(30_000);
    fixture.detectChanges();
    expect(submitButton().disabled).toBe(false);
  });

  it('shows a lockout that is already running, and counts it as the login does', () => {
    submit();
    http
      .expectOne('/api/auth/password')
      .flush(
        { detail: 'Too many attempts. Try again in 30 seconds.' },
        { status: 429, statusText: 'Too Many Requests', headers: { 'Retry-After': '30' } },
      );
    fixture.detectChanges();
    expect(alert()).toBe('Too many attempts. Try again in 30 seconds.');
    expect(submitButton().disabled).toBe(true);
  });

  it('refuses a new password that is too long without asking the API', () => {
    submit('the old one', 'x'.repeat(257));
    expect(alert()).toBe('Use 12 to 256 characters.');
    http.expectNone('/api/auth/password');
  });

  it('says so when the API cannot be reached', () => {
    submit();
    http.expectOne('/api/auth/password').error(new ProgressEvent('error'), { status: 0 });
    fixture.detectChanges();
    expect(alert()).toContain('Could not reach the local API');
  });

  describe('when the session ended under the change', () => {
    const ended = { status: 401, statusText: 'Unauthorized' };

    it('says Not saved, keeps every typed field and offers Retry', () => {
      submit('the old one', 'a new password');
      http.expectOne('/api/auth/password').flush({ detail: 'Log in first.' }, ended);
      fixture.detectChanges();
      expect(alert()).toBe('Not saved Â· Retry');
      expect(field('current-password').value).toBe('the old one');
      expect(field('new-password').value).toBe('a new password');
      expect(field('new-password-again').value).toBe('a new password');
    });

    it('sends the change once more on Retry, and only then', () => {
      submit('the old one', 'a new password');
      http.expectOne('/api/auth/password').flush({ detail: 'Log in first.' }, ended);
      fixture.detectChanges();
      http.expectNone('/api/auth/password');
      (root().querySelector('[role="alert"] button') as HTMLButtonElement).click();
      fixture.detectChanges();
      const again = http.expectOne('/api/auth/password');
      expect(again.request.body).toEqual({ current: 'the old one', new: 'a new password' });
      again.flush(null, noContent);
      fixture.detectChanges();
      expect(TestBed.inject(Snackbar).current()?.text).toBe('Password changed. Other logins have ended.');
      expect(close).toHaveBeenCalled();
    });
  });

  it('keeps no password in the browser storage', () => {
    submit('the old one', 'a new password');
    http.expectOne('/api/auth/password').flush(null, noContent);
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });
});
