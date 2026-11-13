import { Dialog, DialogRef } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { vi } from 'vitest';
import { AuthService } from '../../auth.service';
import { SESSION_CHANNEL } from '../../session-sync';
import { FakeSessionChannel } from '../../testing/session-channel';
import { EraseAll } from './erase-all';

describe('Erase all data popup', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<EraseAll>;
  const close = vi.fn();
  const closeAll = vi.fn();
  const navigate = vi.fn().mockResolvedValue(true);

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: new FakeSessionChannel() },
        { provide: DialogRef, useValue: { close } },
        { provide: Dialog, useValue: { closeAll } },
        { provide: Router, useValue: { navigateByUrl: navigate } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthService).status.set({ password_set: true, logged_in: true });
    fixture = TestBed.createComponent(EraseAll);
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const field = (id: string) => root().querySelector(`#${id}`) as HTMLInputElement;
  const alert = () => root().querySelector('[role="alert"]')?.textContent?.trim();

  function submit(password: string, word: string) {
    field('erase-password').value = password;
    field('erase-word').value = word;
    (root().querySelector('button[type="submit"]') as HTMLButtonElement).click();
    fixture.detectChanges();
  }

  it('says what goes, what stays, and asks for the password and the word', () => {
    expect(root().querySelector('#dialog-frame-title')?.textContent?.trim()).toBe('Erase all data');
    expect(root().textContent).toContain('cannot be undone');
    expect(root().textContent).toContain('setup code');
    expect([...root().querySelectorAll('form label')].map((l) => l.textContent?.trim())).toEqual([
      'Your password',
      'Type erase to confirm',
    ]);
  });

  it('asks the API nothing until both are given', () => {
    submit('', 'erase');
    expect(alert()).toBe('Enter your password.');
    submit('the password', 'yes');
    expect(alert()).toBe('Type the word erase to confirm.');
    http.expectNone('/api/data/erase');
  });

  it('erases, forgets the session, closes every popup and goes to the first-run setup', () => {
    submit('the password', ' Erase ');
    const req = http.expectOne('/api/data/erase');
    expect(req.request.body).toEqual({ password: 'the password', confirm: 'erase' });
    req.flush(null, { status: 204, statusText: 'No Content' });
    fixture.detectChanges();
    expect(TestBed.inject(AuthService).status()).toEqual({ password_set: false, logged_in: false });
    expect(closeAll).toHaveBeenCalled();
    expect(navigate).toHaveBeenCalledWith('/setup');
    expect(field('erase-password').value).toBe('');
  });

  it('shows a wrong password, empties that field, and stays logged in', () => {
    submit('not it', 'erase');
    http
      .expectOne('/api/data/erase')
      .flush({ detail: 'Wrong password.' }, { status: 403, statusText: 'Forbidden' });
    fixture.detectChanges();
    expect(alert()).toBe('Wrong password.');
    expect(field('erase-password').value).toBe('');
    expect(TestBed.inject(AuthService).loggedIn()).toBe(true);
  });

  it('closes with Keep my data, sending nothing', () => {
    close.mockClear();
    [...root().querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Keep my data')!
      .click();
    expect(close).toHaveBeenCalledTimes(1);
    http.expectNone('/api/data/erase');
  });
});
