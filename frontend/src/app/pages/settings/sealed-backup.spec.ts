import { DialogRef } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { Snackbar } from '../../shared/snackbar';
import { SealedBackup } from './sealed-backup';

describe('Sealed backup popup', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<SealedBackup>;
  const close = vi.fn();

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: DialogRef, useValue: { close } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(SealedBackup);
    fixture.detectChanges();
  });

  afterEach(() => {
    http.verify();
    vi.restoreAllMocks();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const field = (id: string) => root().querySelector(`#${id}`) as HTMLInputElement;
  const alert = () => root().querySelector('[role="alert"]')?.textContent?.trim();

  function submit(first: string, second = first) {
    field('backup-passphrase').value = first;
    field('backup-passphrase-again').value = second;
    (root().querySelector('button[type="submit"]') as HTMLButtonElement).click();
    fixture.detectChanges();
  }

  it('is titled Sealed backup, with a labelled password field for each entry and the rule', () => {
    expect(root().querySelector('#dialog-frame-title')?.textContent?.trim()).toBe('Sealed backup');
    expect([...root().querySelectorAll('form label')].map((l) => l.textContent?.trim())).toEqual([
      'Passphrase',
      'Passphrase again',
    ]);
    expect(field('backup-passphrase').type).toBe('password');
    expect(root().querySelector('#backup-rule')?.textContent).toContain('12 to 256 characters');
  });

  it('refuses a short passphrase and two entries that differ without asking the API', () => {
    submit('too short');
    expect(alert()).toBe('Use 12 to 256 characters.');
    submit('a long enough passphrase', 'a different long passphrase');
    expect(alert()).toBe('The two entries differ.');
    http.expectNone('/api/backup/zip/sealed');
  });

  it('sends the passphrase in the body, saves the file under the name the server gave, and says so', () => {
    const save = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:test');
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    close.mockClear();
    submit('a long enough passphrase');
    const req = http.expectOne('/api/backup/zip/sealed');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ passphrase: 'a long enough passphrase' });
    req.flush(new Blob(['sealed']), {
      headers: {
        'Content-Disposition': 'attachment; filename="fintrack-backup-2026-11-13.ftbackup"',
      },
    });
    fixture.detectChanges();
    expect(save).toHaveBeenCalledTimes(1);
    expect(close).toHaveBeenCalledTimes(1);
    expect(TestBed.inject(Snackbar).current()?.text).toContain('Keep the passphrase');
    expect(field('backup-passphrase').value).toBe('');
  });

  it('keeps the popup open and says nothing was made when the server refuses', () => {
    close.mockClear();
    submit('a long enough passphrase');
    http
      .expectOne('/api/backup/zip/sealed')
      .flush(new Blob(['{}']), { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    expect(alert()).toBe('Could not make the backup. Try again.');
    expect(close).not.toHaveBeenCalled();
  });
});
