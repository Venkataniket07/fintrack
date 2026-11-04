import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { DialogRef } from '@angular/cdk/dialog';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { AuthService } from '../../auth.service';
import { SESSION_CHANNEL } from '../../session-sync';
import { FakeSessionChannel } from '../../testing/session-channel';
import { SettingsDialog } from './settings-dialog';

describe('Settings popup', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<SettingsDialog>;
  const close = vi.fn();
  const forbidden = { status: 403, statusText: 'Forbidden' };
  const noContent = { status: 204, statusText: 'No Content' };

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: 'imports', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: new FakeSessionChannel() },
        { provide: DialogRef, useValue: { close } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthService).status.set({ password_set: true, logged_in: true });
    fixture = TestBed.createComponent(SettingsDialog);
    fixture.detectChanges();
    http.expectOne('/api/settings/recovery').flush({ on: false, created_at: null });
    http.expectOne('/api/settings/session').flush({
      idle_seconds: 600,
      max_seconds: 43200,
      idle_min: 120,
      idle_max: 3600,
      max_min: 3600,
      max_max: 86400,
      idle_default: 600,
      max_default: 43200,
    });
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
  const status = () => root().querySelector('[role="status"]')?.textContent?.trim();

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

  it('is a popup titled Settings with a Close button, and no page heading', () => {
    expect(root().querySelector('#dialog-frame-title')?.textContent?.trim()).toBe('Settings');
    expect(root().querySelector('h1')).toBeNull();
    (root().querySelector('button[aria-label="Close"]') as HTMLButtonElement).click();
    expect(close).toHaveBeenCalled();
  });

  it('has a labelled field for each password and the rule', () => {
    const labels = [...root().querySelectorAll('section[aria-labelledby="password-title"] form label')].map((l) =>
      l.textContent?.trim(),
    );
    expect(labels).toEqual(['Current password', 'New password', 'New password again']);
    for (const id of ['current-password', 'new-password', 'new-password-again']) {
      expect(field(id).type).toBe('password');
      expect(root().querySelector(`label[for="${id}"]`)).not.toBeNull();
    }
    expect(field('current-password').autocomplete).toBe('current-password');
    expect(field('new-password').autocomplete).toBe('new-password');
    expect(root().textContent).toContain('8 to 256 characters');
    expect(root().textContent).toContain('Other logins end; this one stays');
  });

  it('has the password section first, then the recovery code, the session limits and the rest, each a labelled section', () => {
    const titles = [...root().querySelectorAll('section[aria-labelledby] h3')].map((h) => h.textContent?.trim());
    expect(titles).toEqual([
      'Password',
      'Recovery code',
      'Session limits',
      'Full backup',
      'Transactions as a spreadsheet',
      'Export for moving the data',
      'Getting the data back',
      'Statements',
      'Where your data lives',
      'FinTrack',
      'Address',
    ]);
    for (const s of root().querySelectorAll('section[aria-labelledby]')) {
      const id = s.getAttribute('aria-labelledby') ?? '';
      expect(s.querySelector(`#${id}`)).not.toBeNull();
    }
  });

  describe('areas', () => {
    const areaButtons = () => [...root().querySelectorAll<HTMLButtonElement>('nav[aria-label="Settings areas"] button')];
    const section = (titleId: string) => root().querySelector<HTMLElement>(`section[aria-labelledby="${titleId}"]`)!;
    const shown = (titleId: string) => section(titleId).closest('[inert]') === null;

    it('lists the four areas, with Security open', () => {
      expect(areaButtons().map((b) => b.textContent?.trim())).toEqual([
        'Security',
        'Sessions',
        'Backup & data',
        'About',
      ]);
      expect(areaButtons().map((b) => b.getAttribute('aria-current'))).toEqual(['page', null, null, null]);
    });

    it('shows the password and the recovery code under Security and the session limits under Sessions only', () => {
      expect([shown('password-title'), shown('recovery-title'), shown('session-title')]).toEqual([true, true, false]);
      areaButtons()[1].click();
      fixture.detectChanges();
      expect([shown('password-title'), shown('recovery-title'), shown('session-title')]).toEqual([false, false, true]);
      expect(areaButtons().map((b) => b.getAttribute('aria-current'))).toEqual([null, 'page', null, null]);
    });

    it('opens each of the other areas on its own', () => {
      areaButtons()[2].click();
      fixture.detectChanges();
      expect(['password-title', 'session-title', 'backup-title', 'about-title'].map(shown)).toEqual([
        false,
        false,
        true,
        false,
      ]);
      areaButtons()[3].click();
      fixture.detectChanges();
      expect(['password-title', 'session-title', 'backup-title', 'about-title'].map(shown)).toEqual([
        false,
        false,
        false,
        true,
      ]);
    });

    it('keeps the closed area in the layout, invisible and inert, so the popup does not change size', () => {
      const closed = () => root().querySelectorAll('.area.closed');
      expect(root().querySelector('[hidden].area')).toBeNull();
      expect(closed().length).toBe(3);
      expect([...closed()].every((a) => a.hasAttribute('inert'))).toBe(true);
      areaButtons()[1].click();
      fixture.detectChanges();
      expect(root().querySelector('[hidden].area')).toBeNull();
      expect(closed().length).toBe(3);
      expect(root().querySelector('.area.closed #password-title')).not.toBeNull();
      expect([...closed()].every((a) => a.hasAttribute('inert'))).toBe(true);
    });

    it('keeps what was typed in the password fields while another area is open', () => {
      fill('the old one', 'a new password', 'a new password');
      areaButtons()[1].click();
      fixture.detectChanges();
      areaButtons()[0].click();
      fixture.detectChanges();
      expect(field('current-password').value).toBe('the old one');
      expect(field('new-password').value).toBe('a new password');
    });

    it('is a wide popup, so the list of areas sits beside the section', () => {
      expect(root().querySelector('app-dialog-frame')?.classList.contains('wide')).toBe(true);
    });
  });

  describe('Backup & data and About', () => {
    const open = (i: number) => {
      root().querySelectorAll<HTMLButtonElement>('nav[aria-label="Settings areas"] button')[i].click();
      fixture.detectChanges();
    };
    const link = (name: string) =>
      [...root().querySelectorAll<HTMLAnchorElement>('a')].find((a) => a.textContent?.replace(/\s+/g, ' ').trim() === name)!;
    const text = (id: string) => root().querySelector(`section[aria-labelledby="${id}"]`)?.textContent?.replace(/\s+/g, ' ') ?? '';

    it.each([
      ['Download the backup (zip)', '/api/backup/zip'],
      ['Download the transactions (CSV)', '/api/backup/transactions.csv'],
      ['Download the export (JSON)', '/api/backup/export.json'],
    ])('offers "%s" as a download link to %s', (label, href) => {
      open(2);
      const a = link(label);
      expect(a).toBeDefined();
      expect(a.getAttribute('href')).toBe(href);
      expect(a.hasAttribute('download')).toBe(true);
    });

    it('makes no request of its own: the downloads are plain links', () => {
      open(2);
      expect(root().querySelectorAll('a[download]').length).toBe(3);
    });

    it('says what each file holds and what it leaves out', () => {
      expect(text('backup-title')).toContain('every stored statement file');
      expect(text('csv-title')).toContain('Confirmed and suggested transfers are marked, not removed');
      expect(text('json-title')).toContain('no password hash and no statement files');
    });

    it('says how the data is loaded back, with the command', () => {
      expect(text('restore-title')).toContain('python -m app.tools.load_export');
      expect(text('restore-title')).toContain('refuses a database that already has data');
    });

    it('leads to Import a statement, and closes the popup on the way', () => {
      open(2);
      const go = vi.spyOn(TestBed.inject(Router), 'navigateByUrl');
      close.mockClear();
      link('Import a statement').click();
      expect(go.mock.calls[0][0].toString()).toBe('/imports');
      expect(close).toHaveBeenCalled();
    });

    it('says where the data lives', () => {
      expect(text('where-title')).toContain('On this computer only. Nothing is sent anywhere.');
    });

    it('names the app and the address that opened it', () => {
      expect(text('about-title')).toContain('Personal finance for Indian bank statements.');
      expect(text('address-title')).toContain(window.location.host);
    });
  });

  it('asks for the current password instead of sending without it', () => {
    submit('', 'a new password');
    expect(alert()).toBe('Enter your current password.');
    http.expectNone('/api/auth/password');
  });

  it('refuses a short new password without asking the API', () => {
    submit('the old one', 'short');
    expect(alert()).toBe('Use 8 to 256 characters.');
    http.expectNone('/api/auth/password');
  });

  it('refuses two new entries that differ without asking the API', () => {
    submit('the old one', 'long enough one', 'long enough two');
    expect(alert()).toBe('The two entries differ.');
    http.expectNone('/api/auth/password');
  });

  it('changes the password, says so, empties the fields and keeps you logged in', () => {
    submit('the old one', 'a new password');
    const req = http.expectOne('/api/auth/password');
    expect(req.request.body).toEqual({ current: 'the old one', new: 'a new password' });
    req.flush(null, noContent);
    fixture.detectChanges();
    expect(status()).toBe('Password changed. Other logins have ended; this one stays.');
    expect(field('current-password').value).toBe('');
    expect(field('new-password').value).toBe('');
    expect(field('new-password-again').value).toBe('');
    expect(TestBed.inject(AuthService).loggedIn()).toBe(true);
  });

  it('forgets the success message when you start another change', () => {
    submit('the old one', 'a new password');
    http.expectOne('/api/auth/password').flush(null, noContent);
    fixture.detectChanges();
    submit('', 'another one here');
    expect(status()).toBeUndefined();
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
    expect(alert()).toBe('Use 8 to 256 characters.');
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
      expect(alert()).toBe('Not saved · Retry');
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
      expect(status()).toBe('Password changed. Other logins have ended; this one stays.');
    });
  });

  it('keeps no password in the browser storage', () => {
    submit('the old one', 'a new password');
    http.expectOne('/api/auth/password').flush(null, noContent);
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });
});
