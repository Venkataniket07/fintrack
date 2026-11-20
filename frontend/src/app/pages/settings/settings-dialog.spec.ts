import { Dialog, DialogRef } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { Subject } from 'rxjs';
import { vi } from 'vitest';
import { HistoryService } from '../../history.service';
import { InfoDialog } from '../../shared/info';
import { LimitsDialog } from './limits-dialog';
import { PasswordDialog } from './password-dialog';
import { RecoveryDialog } from './recovery-dialog';
import { HealthService } from '../../health.service';
import { RestoreDialog } from './restore-dialog';
import { SealedBackup } from './sealed-backup';
import { EraseAll } from './erase-all';
import { StoredStatements } from './stored-statements';
import { SettingsDialog } from './settings-dialog';
import { ImportLauncher } from '../../shared/open-import';

describe('Settings popup', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<SettingsDialog>;
  let opened: Subject<boolean | undefined>;
  let open: ReturnType<typeof vi.spyOn>;
  const close = vi.fn();

  const LIMITS = {
    idle_seconds: 600,
    max_seconds: 43200,
    idle_min: 120,
    idle_max: 3600,
    max_min: 3600,
    max_max: 86400,
    idle_default: 600,
    max_default: 43200,
  };

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: 'imports', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: DialogRef, useValue: { close } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    opened = new Subject<boolean | undefined>();
    open = vi.spyOn(TestBed.inject(Dialog), 'open').mockReturnValue({ closed: opened } as never);
    fixture = TestBed.createComponent(SettingsDialog);
    fixture.detectChanges();
    http.expectOne('/api/settings/password').flush({ changed_at: '2026-10-03T10:00:00+00:00' });
    http.expectOne('/api/settings/recovery').flush({ on: false, created_at: null });
    http.expectOne('/api/settings/session').flush(LIMITS);
    http.expectOne('/api/settings/storage').flush({ used_bytes: 1024, limit_bytes: 1073741824, files: 1 });
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const areaButtons = () => [...root().querySelectorAll<HTMLButtonElement>('nav[aria-label="Settings areas"] button')];
  const show = (i: number) => {
    areaButtons()[i].click();
    fixture.detectChanges();
  };
  const flat = (e: Element | null | undefined) => e?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
  const row = (title: string) =>
    [...root().querySelectorAll<HTMLElement>('.srow')].find((r) => flat(r.querySelector('.t')).startsWith(title))!;
  const press = (name: string, within: ParentNode = root()) => {
    const b = [...within.querySelectorAll<HTMLElement>('button, a')].find((x) => flat(x) === name)!;
    b.click();
    fixture.detectChanges();
    return b;
  };
  const reload = (url: string): TestRequest => http.expectOne(url);

  it('shows usage and refreshes it after deleting stored statements', () => {
    show(2);
    expect(flat(row('Stored statements'))).toContain('1.0 KiB of 1.0 GiB used');
    press('Delete stored statements…');
    expect(open.mock.calls[0][0]).toBe(StoredStatements);
    opened.next(false);
    reload('/api/settings/storage').flush({ used_bytes: 0, limit_bytes: 1073741824, files: 0 });
    fixture.detectChanges();
    expect(row('Stored statements').querySelector('button')?.disabled).toBe(true);
  });

  describe('History behind the popup', () => {
    const asked = () => http.match((r) => r.url.startsWith('/api/imports'));

    it('is read again, quietly, once stored statements were deleted', () => {
      const history = TestBed.inject(HistoryService);
      history.state.set('ready');
      show(2);
      press('Delete stored statements…');
      opened.next(true);
      reload('/api/settings/storage').flush({ used_bytes: 0, limit_bytes: 1073741824, files: 0 });
      const urls = asked().map((r) => r.request.url);
      expect(urls.sort()).toEqual(['/api/imports', '/api/imports/coverage']);
      expect(history.state()).toBe('ready');
    });

    it('is left alone when nothing was deleted', () => {
      show(2);
      press('Delete stored statements…');
      opened.next(false);
      reload('/api/settings/storage').flush({ used_bytes: 1024, limit_bytes: 1073741824, files: 1 });
      expect(asked()).toHaveLength(0);
    });
  });

  it('is a popup titled Settings with a Close button, and no page heading', () => {
    expect(root().querySelector('#dialog-frame-title')?.textContent?.trim()).toBe('Settings');
    expect(root().querySelector('h1')).toBeNull();
    (root().querySelector('button[aria-label="Close"]') as HTMLButtonElement).click();
    expect(close).toHaveBeenCalled();
  });

  it('has an info icon beside the title that opens what Settings is for', () => {
    const info = root().querySelector<HTMLButtonElement>('header app-info button')!;
    expect(info.getAttribute('aria-label')).toBe('About Settings');
    expect(root().querySelector('#dialog-frame-title')?.nextElementSibling?.tagName).toBe('APP-INFO');
    info.click();
    expect((open.mock.calls[0] as unknown[])[0]).toBe(InfoDialog);
  });

  describe('areas', () => {
    const card = (id: string) => root().querySelector<HTMLElement>(`section[aria-labelledby="${id}"]`)!;
    const shown = (id: string) => card(id).closest('[inert]') === null;
    const ids = ['security-title', 'sessions-title', 'data-title', 'about-title'];

    it('lists the four areas, with Security open', () => {
      expect(areaButtons().map((b) => flat(b))).toEqual(['Security', 'Sessions', 'Backup & data', 'About']);
      expect(areaButtons().map((b) => b.getAttribute('aria-current'))).toEqual(['page', null, null, null]);
    });

    it('gives each area one card headed with its name', () => {
      expect(ids.map((id) => flat(card(id).querySelector('h3')))).toEqual([
        'Security',
        'Sessions',
        'Backup & data',
        'About',
      ]);
    });

    it('opens one area at a time', () => {
      expect(ids.map(shown)).toEqual([true, false, false, false]);
      show(2);
      expect(ids.map(shown)).toEqual([false, false, true, false]);
      expect(areaButtons().map((b) => b.getAttribute('aria-current'))).toEqual([null, null, 'page', null]);
      show(3);
      expect(ids.map(shown)).toEqual([false, false, false, true]);
    });

    it('keeps the closed areas in the layout, invisible and inert, so the popup does not change size', () => {
      const closed = () => [...root().querySelectorAll('.area.closed')];
      expect(root().querySelector('[hidden].area')).toBeNull();
      expect(closed().length).toBe(3);
      expect(closed().every((a) => a.hasAttribute('inert'))).toBe(true);
      show(1);
      expect(closed().length).toBe(3);
      expect(root().querySelector('.area.closed #security-title')).not.toBeNull();
    });

    it('is a wide popup, so the list of areas sits beside the card', () => {
      expect(root().querySelector('app-dialog-frame')?.classList.contains('wide')).toBe(true);
    });
  });

  describe('Security', () => {
    it('has a Password row whose button opens the change-password popup and gives focus back to it', () => {
      expect(flat(row('Password').querySelector('.d'))).toBe(
        'Last changed 03 Oct 2026. Changing it ends your other logins.',
      );
      const button = press('Change password');
      expect(open).toHaveBeenCalledTimes(1);
      const [component, config] = open.mock.calls[0] as [unknown, { restoreFocus: HTMLElement }];
      expect(component).toBe(PasswordDialog);
      expect(config.restoreFocus).toBe(button);
    });

    it('reads the date again when the password popup closes', () => {
      press('Change password');
      opened.next(undefined);
      reload('/api/settings/password').flush({ changed_at: '2026-11-04T09:30:00+00:00' });
      fixture.detectChanges();
      expect(flat(row('Password').querySelector('.d'))).toContain('Last changed 04 Nov 2026.');
    });

    it('leaves the date out when the app does not know it', () => {
      fixture.destroy();
      fixture = TestBed.createComponent(SettingsDialog);
      fixture.detectChanges();
      http.expectOne('/api/settings/password').flush({ changed_at: null });
      http.expectOne('/api/settings/recovery').flush({ on: false, created_at: null });
      http.expectOne('/api/settings/session').flush(LIMITS);
      http.expectOne('/api/settings/storage').flush({ used_bytes: 1024, limit_bytes: 1073741824, files: 1 });
      fixture.detectChanges();
      expect(flat(row('Password').querySelector('.d'))).toBe('Changing it ends your other logins.');
    });

    it('says the recovery code is off, and the button opens its popup', () => {
      expect(flat(row('Recovery code').querySelector('.t'))).toBe('Recovery code Off');
      expect(flat(row('Recovery code').querySelector('.d'))).toContain('it is off unless you turn it on');
      press('Turn on');
      expect((open.mock.calls[0] as unknown[])[0]).toBe(RecoveryDialog);
    });

    it('reads the state again when the recovery popup closes', () => {
      press('Turn on');
      opened.next(undefined);
      reload('/api/settings/recovery').flush({ on: true, created_at: '2026-10-03T10:00:00+00:00' });
      fixture.detectChanges();
      expect(flat(row('Recovery code').querySelector('.t'))).toBe('Recovery code On');
      expect(flat(row('Recovery code').querySelector('.d'))).toContain('Made on');
      expect(flat(row('Recovery code').querySelector('button'))).toBe('Turn off');
    });

    it('says so when the setting cannot be read, and reads it again on Retry', () => {
      fixture.destroy();
      fixture = TestBed.createComponent(SettingsDialog);
      fixture.detectChanges();
      http.expectOne('/api/settings/password').flush({ changed_at: null });
      http.expectOne('/api/settings/recovery').error(new ProgressEvent('error'));
      http.expectOne('/api/settings/session').flush(LIMITS);
      http.expectOne('/api/settings/storage').flush({ used_bytes: 1024, limit_bytes: 1073741824, files: 1 });
      fixture.detectChanges();
      expect(flat(row('Recovery code').querySelector('.d'))).toContain('Could not read');
      press('Retry', row('Recovery code'));
      reload('/api/settings/recovery').flush({ on: false, created_at: null });
    });
  });

  describe('Sessions', () => {
    beforeEach(() => show(1));

    it('shows how long a login lasts, in the units a person thinks in', () => {
      expect(flat(row('Idle time').querySelector('.v'))).toBe('10 minutes');
      expect(flat(row('Longest session').querySelector('.v'))).toBe('12 hours');
    });

    it('says what each limit means, including the warning before the idle limit', () => {
      expect(flat(row('Idle time').querySelector('.d'))).toContain('A warning comes 2 minutes before');
      expect(flat(row('Longest session').querySelector('.d'))).toContain('log in again after this long');
    });

    it('opens the limits popup from its own row, and reads the values again when it closes', () => {
      press('Change limits');
      expect((open.mock.calls[0] as unknown[])[0]).toBe(LimitsDialog);
      opened.next(undefined);
      reload('/api/settings/session').flush({ ...LIMITS, idle_seconds: 1800, max_seconds: 7200 });
      fixture.detectChanges();
      expect(flat(row('Idle time').querySelector('.v'))).toBe('30 minutes');
      expect(flat(row('Longest session').querySelector('.v'))).toBe('2 hours');
    });

    it('says one minute and one hour in the singular', () => {
      fixture.destroy();
      fixture = TestBed.createComponent(SettingsDialog);
      fixture.detectChanges();
      http.expectOne('/api/settings/password').flush({ changed_at: null });
      http.expectOne('/api/settings/recovery').flush({ on: false, created_at: null });
      http.expectOne('/api/settings/session').flush({ ...LIMITS, idle_seconds: 60, max_seconds: 3600 });
      http.expectOne('/api/settings/storage').flush({ used_bytes: 1024, limit_bytes: 1073741824, files: 1 });
      fixture.detectChanges();
      expect(flat(row('Idle time').querySelector('.v'))).toBe('1 minute');
      expect(flat(row('Longest session').querySelector('.v'))).toBe('1 hour');
    });
  });

  describe('Backup & data', () => {
    beforeEach(() => show(2));

    it.each([
      ['Backup', 'Download the backup (zip)', '/api/backup/zip'],
      ['Transactions as a spreadsheet', 'Download the transactions (CSV)', '/api/backup/transactions.csv'],
      ['Export for moving the data', 'Download the export (JSON)', '/api/backup/export.json'],
    ])('has a %s row with "%s" as a download link to %s', (title, label, href) => {
      const a = [...row(title).querySelectorAll('a')].find((x) => flat(x) === label)!;
      expect(a.getAttribute('href')).toBe(href);
      expect(a.hasAttribute('download')).toBe(true);
    });

    it('makes no request of its own: the downloads are plain links', () => {
      expect(root().querySelectorAll('a[download]').length).toBe(3);
    });

    it('says what each file holds and what it leaves out', () => {
      expect(flat(row('Backup').querySelector('.d'))).toContain('every stored statement file');
      expect(flat(row('Transactions as a spreadsheet').querySelector('.d'))).toContain(
        'Confirmed and suggested transfers are marked, not removed',
      );
      expect(flat(row('Export for moving the data').querySelector('.d'))).toContain(
        'no password hash and no statement files',
      );
    });

    it('explains how the data is loaded back in a popup of its own', () => {
      press('How to restore');
      expect((open.mock.calls[0] as unknown[])[0]).toBe(RestoreDialog);
    });

    it('opens the sealed backup popup from its own row', () => {
      press('Make a sealed backup');
      expect((open.mock.calls[0] as unknown[])[0]).toBe(SealedBackup);
    });

    it('opens the erase popup from a row set apart as dangerous', () => {
      press('Erase all data…');
      expect((open.mock.calls[0] as unknown[])[0]).toBe(EraseAll);
      expect(row('Erase all data').querySelector('button')?.classList).toContain('danger');
    });

    it('opens the Import popup, and closes this one on the way', () => {
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      close.mockClear();
      press('Import a statement');
      expect(opens).toHaveBeenCalledTimes(1);
      expect(close).toHaveBeenCalled();
    });

    it('says where the data lives', () => {
      expect(flat(row('Where your data lives').querySelector('.d'))).toBe(
        'On this computer only. Nothing is sent anywhere. FinTrack does not encrypt these files: turn on disk encryption (BitLocker on Windows, FileVault on a Mac).',
      );
      expect(flat(row('Where your data lives').querySelector('.v'))).toBe('This computer');
    });
  });

  describe('About', () => {
    beforeEach(() => show(3));

    it('shows the version once the API has said it, and none before', () => {
      expect(row('FinTrack').querySelector('.v')).toBeNull();
      TestBed.inject(HealthService).version.set('0.1.0');
      fixture.detectChanges();
      expect(flat(row('FinTrack').querySelector('.v'))).toBe('Version 0.1.0');
    });

    it('names the app', () => {
      expect(flat(row('FinTrack').querySelector('.d'))).toBe('Personal finance for Indian bank statements.');
    });

    it('gives the address that opened it', () => {
      expect(flat(row('Address').querySelector('.d'))).toBe('Only this computer can open the app.');
      expect(flat(row('Address').querySelector('.v'))).toBe(window.location.host);
    });
  });
});
