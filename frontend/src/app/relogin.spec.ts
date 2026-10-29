import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { ReloginService } from './relogin';
import { SESSION_CHANNEL } from './session-sync';
import { FakeSessionChannel } from './testing/session-channel';

@Component({ template: '' })
class Blank {}

describe('ReloginService and its box', () => {
  let http: HttpTestingController;
  let relogin: ReloginService;
  let answers: boolean[];
  const settle = () => new Promise((resolve) => setTimeout(resolve));
  const box = () => document.querySelector('app-relogin-dialog') as HTMLElement | null;
  const field = () => box()?.querySelector('input') as HTMLInputElement;
  const submit = () => (box()?.querySelector('button[type="submit"]') as HTMLButtonElement).click();
  const message = () => box()?.querySelector('[role="alert"]')?.textContent?.trim();

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([
          { path: 'login', component: Blank },
          { path: '', component: Blank },
        ]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: new FakeSessionChannel() },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    relogin = TestBed.inject(ReloginService);
    answers = [];
    relogin.ask().subscribe((ok) => answers.push(ok));
    TestBed.tick();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    http.verify();
  });

  it('is a labelled dialog that says the page and the typed text stay as they are', () => {
    const dialog = document.querySelector('[role="dialog"]');
    const title = document.getElementById(dialog?.getAttribute('aria-labelledby') ?? '');
    expect(title?.textContent).toBe('Your session ended');
    expect(box()?.textContent).toContain('This page and anything you typed stay as they are');
    expect(field().type).toBe('password');
    expect(box()?.querySelector('label')?.getAttribute('for')).toBe(field().id);
  });

  it('says nothing about unsaved changes when only reads were refused', () => {
    expect(box()?.textContent).not.toContain('not saved');
  });

  it('says a change was not saved, and that nothing is sent again by itself, once a write was refused', () => {
    relogin.writeRefused();
    TestBed.tick();
    expect(box()?.textContent).toContain('A change was not saved');
    expect(box()?.textContent).toContain('Press Retry on the page after you log in');
  });

  it('forgets the refused writes once the box is answered', async () => {
    relogin.writeRefused();
    relogin.dismiss();
    await settle();
    relogin.ask().subscribe();
    TestBed.tick();
    expect(box()?.textContent).not.toContain('not saved');
  });

  it('puts the cursor in the password field', async () => {
    await settle();
    TestBed.tick();
    expect(document.activeElement).toBe(field());
  });

  it('cannot be closed by Escape or a click outside, only by answering it', () => {
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    (document.querySelector('.cdk-overlay-backdrop') as HTMLElement).click();
    expect(box()).not.toBeNull();
    expect(answers).toEqual([]);
  });

  it('asks for the password instead of sending an empty one', () => {
    submit();
    TestBed.tick();
    expect(message()).toBe('Enter the password.');
  });

  it('answers yes after a good login and closes', async () => {
    field().value = 'right one';
    submit();
    http.expectOne('/api/auth/login').flush({ password_set: true, logged_in: true });
    await settle();
    expect(answers).toEqual([true]);
    expect(box()).toBeNull();
  });

  it('shows the wrong-password message, empties the field and stays open', async () => {
    field().value = 'not it';
    submit();
    http
      .expectOne('/api/auth/login')
      .flush({ detail: 'Wrong password.' }, { status: 401, statusText: 'Unauthorized' });
    await settle();
    TestBed.tick();
    expect(message()).toBe('Wrong password.');
    expect(field().value).toBe('');
    expect(answers).toEqual([]);
  });

  it('blocks another try while the server asks for a wait', async () => {
    field().value = 'again';
    submit();
    http
      .expectOne('/api/auth/login')
      .flush(
        { detail: 'Too many attempts. Try again in 30 seconds.' },
        { status: 429, statusText: 'Too Many Requests', headers: { 'Retry-After': '30' } },
      );
    await settle();
    TestBed.tick();
    expect((box()?.querySelector('button[type="submit"]') as HTMLButtonElement).disabled).toBe(
      true,
    );
  });

  it('answers no, and goes to the login page, on request', async () => {
    (box()?.querySelector('button[type="button"]') as HTMLButtonElement).click();
    await settle();
    expect(answers).toEqual([false]);
    expect(TestBed.inject(Router).url).toBe('/login?next=%2F');
  });

  it('answers no when something else closes it, such as another tab logging out', async () => {
    relogin.dismiss();
    await settle();
    expect(answers).toEqual([false]);
    expect(box()).toBeNull();
  });

  it('opens a new box for a later lapse, not before', () => {
    relogin.ask().subscribe();
    TestBed.tick();
    expect(document.querySelectorAll('app-relogin-dialog').length).toBe(1);
    relogin.dismiss();
    relogin.ask().subscribe();
    TestBed.tick();
    expect(document.querySelectorAll('app-relogin-dialog').length).toBe(1);
  });
});
