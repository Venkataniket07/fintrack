import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { vi } from 'vitest';
import { AuthService } from '../../auth.service';
import { Login } from './login';

@Component({ template: '' })
class Blank {}

describe('Login page', () => {
  let http: HttpTestingController;
  let harness: RouterTestingHarness;
  let router: Router;

  beforeEach(async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([
          { path: 'login', component: Login },
          { path: 'accounts', component: Blank },
          { path: '', component: Blank },
        ]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpTestingController);
    router = TestBed.inject(Router);
    harness = await RouterTestingHarness.create();
  });

  afterEach(() => {
    http.verify();
    vi.useRealTimers();
  });

  const root = () => harness.routeNativeElement as HTMLElement;
  const input = () => root().querySelector('input') as HTMLInputElement;
  const submitButton = () => root().querySelector('button[type="submit"]') as HTMLButtonElement;
  const alert = () => root().querySelector('[role="alert"]')?.textContent?.trim();

  async function open(url = '/login') {
    await harness.navigateByUrl(url, Login);
  }

  async function submit(password: string) {
    input().value = password;
    submitButton().click();
    harness.detectChanges();
  }

  const wrong = { status: 401, statusText: 'Unauthorized' };

  it('has a labelled password field and says the password protects this computer', async () => {
    await open();
    expect(root().querySelector('label')?.textContent).toBe('Password');
    expect(input().type).toBe('password');
    expect(input().id).toBe(root().querySelector('label')?.getAttribute('for'));
    expect(root().textContent).toContain('on this computer');
  });

  it('asks for a password instead of sending an empty one', async () => {
    await open();
    await submit('');
    expect(alert()).toBe('Enter the password.');
  });

  it('shows the wrong-password message and clears the field', async () => {
    await open();
    await submit('not it');
    const req = http.expectOne('/api/auth/login');
    expect(req.request.body).toEqual({ password: 'not it' });
    req.flush({ detail: 'Wrong password.' }, wrong);
    harness.detectChanges();
    expect(alert()).toBe('Wrong password.');
    expect(input().value).toBe('');
    expect(submitButton().disabled).toBe(false);
  });

  it('blocks another try for the wait the API asks for, then allows it', async () => {
    vi.useFakeTimers();
    await open();
    await submit('again');
    http.expectOne('/api/auth/login').flush(
      { detail: 'Too many attempts. Try again in 30 seconds.' },
      { status: 429, statusText: 'Too Many Requests', headers: { 'Retry-After': '30' } },
    );
    harness.detectChanges();
    expect(alert()).toBe('Too many attempts. Try again in 30 seconds.');
    expect(submitButton().disabled).toBe(true);

    vi.advanceTimersByTime(30_000);
    harness.detectChanges();
    expect(submitButton().disabled).toBe(false);
  });

  it('says so when the API cannot be reached', async () => {
    await open();
    await submit('x password');
    http.expectOne('/api/auth/login').error(new ProgressEvent('error'), { status: 0 });
    harness.detectChanges();
    expect(alert()).toContain('Could not reach the local API');
  });

  it('goes to the page it came from after a good login', async () => {
    await open('/login?next=%2Faccounts');
    await submit('right one');
    http.expectOne('/api/auth/login').flush({ password_set: true, logged_in: true });
    await harness.fixture.whenStable();
    expect(router.url).toBe('/accounts');
    expect(TestBed.inject(AuthService).loggedIn()).toBe(true);
  });

  it('ignores a next that points outside the app', async () => {
    await open('/login?next=%2F%2Fexample.com');
    await submit('right one');
    http.expectOne('/api/auth/login').flush({ password_set: true, logged_in: true });
    await harness.fixture.whenStable();
    expect(router.url).toBe('/');
  });
});
