import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { AuthService } from '../../auth.service';
import { Setup } from './setup';

@Component({ template: '' })
class Blank {}

describe('Setup page', () => {
  let http: HttpTestingController;
  let harness: RouterTestingHarness;
  let router: Router;

  beforeEach(async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([
          { path: 'setup', component: Setup },
          { path: '', component: Blank },
        ]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    http = TestBed.inject(HttpTestingController);
    router = TestBed.inject(Router);
    harness = await RouterTestingHarness.create();
    await harness.navigateByUrl('/setup', Setup);
  });

  afterEach(() => http.verify());

  const root = () => harness.routeNativeElement as HTMLElement;
  const field = (id: string) => root().querySelector(`#${id}`) as HTMLInputElement;
  const alert = () => root().querySelector('[role="alert"]')?.textContent?.trim();

  function submit(first: string, second: string, code = 'TEST-CODE') {
    field('code').value = code;
    field('password').value = first;
    field('again').value = second;
    (root().querySelector('button[type="submit"]') as HTMLButtonElement).click();
    harness.detectChanges();
  }

  it('explains the rule, the reset tool, and labels both fields', () => {
    const labels = [...root().querySelectorAll('label')].map((l) => l.textContent);
    expect(labels).toEqual(['Setup code', 'Password', 'Password again']);
    expect(root().textContent).toContain('12 to 256 characters');
    expect(root().textContent).toContain('reset tool');
  });

  it('asks for the setup code before anything else, without asking the API', () => {
    submit('a good password', 'a good password', '  ');
    expect(alert()).toContain('setup code');
  });

  it('refuses a short password without asking the API', () => {
    submit('short', 'short');
    expect(alert()).toBe('Use 12 to 256 characters.');
  });

  it('refuses two entries that differ', () => {
    submit('long enough one', 'long enough two');
    expect(alert()).toBe('The two entries differ.');
  });

  it('sets the password, logs in and goes to the app', async () => {
    submit('a good password', 'a good password');
    const req = http.expectOne('/api/auth/setup');
    expect(req.request.body).toEqual({ password: 'a good password', code: 'TEST-CODE' });
    req.flush({ password_set: true, logged_in: true });
    await harness.fixture.whenStable();
    expect(router.url).toBe('/');
    expect(TestBed.inject(AuthService).loggedIn()).toBe(true);
    expect(field('password')?.value ?? '').toBe('');
  });

  it('shows what the API says when it refuses', () => {
    submit('a good password', 'a good password');
    http
      .expectOne('/api/auth/setup')
      .flush({ detail: 'A password is already set. Log in instead.' }, { status: 409, statusText: 'Conflict' });
    harness.detectChanges();
    expect(alert()).toBe('A password is already set. Log in instead.');
  });
});
