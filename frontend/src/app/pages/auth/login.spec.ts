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

  describe('Use a recovery code', () => {
    const CODE = 'ABCDE-FGHJK-LMNPQ-RSTUV-WXYZ2';
    const url = '/api/auth/recovery/use';
    const noContent = { status: 204, statusText: 'No Content' };
    const field = (id: string) => root().querySelector(`#${id}`) as HTMLInputElement;
    const button = (label: string) =>
      [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label) as
        | HTMLButtonElement
        | undefined;
    const status = () => root().querySelector('[role="status"]')?.textContent?.replace(/\s+/g, ' ').trim();

    async function openForm() {
      await open();
      button('Use a recovery code')!.click();
      harness.detectChanges();
    }

    function recover(code = CODE, first = 'a new password', second = first) {
      field('recovery-code').value = code;
      field('recovery-new').value = first;
      field('recovery-new-again').value = second;
      submitButton().click();
      harness.detectChanges();
    }

    it('is offered in the fold, says it is only for someone who turned it on, and shows no code field yet', async () => {
      await open();
      const fold = root().querySelector('details.fold')!;
      expect(fold.textContent).toContain('Only if you turned one on in Settings');
      expect(fold.contains(button('Use a recovery code') ?? null)).toBe(true);
      expect(root().querySelector('#recovery-code')).toBeNull();
    });

    it('swaps the password form for a labelled code form, and Back returns to the log in', async () => {
      await openForm();
      expect(root().querySelector('h1')?.textContent?.trim()).toBe('Use a recovery code');
      const labels = [...root().querySelectorAll('label')].map((l) => l.textContent?.trim());
      expect(labels).toEqual(['Recovery code', 'New password', 'New password again']);
      expect(field('recovery-code').autocomplete).toBe('off');
      expect(field('recovery-new').type).toBe('password');
      expect(field('recovery-new').autocomplete).toBe('new-password');
      expect(root().querySelector('#password')).toBeNull();
      button('Back to log in')!.click();
      harness.detectChanges();
      expect(root().querySelector('h1')?.textContent?.trim()).toBe('Log in');
      expect(root().querySelector('#password')).not.toBeNull();
    });

    it('asks for the code instead of sending nothing', async () => {
      await openForm();
      recover('');
      expect(alert()).toBe('Enter the recovery code.');
      http.expectNone(url);
    });

    it('refuses a new password of the wrong length or one typed differently twice, without asking the API', async () => {
      await openForm();
      recover(CODE, 'short');
      expect(alert()).toBe('Use 12 to 256 characters.');
      recover(CODE, 'a new password', 'another one');
      expect(alert()).toBe('The two entries differ.');
      http.expectNone(url);
    });

    it('sends the code and the new password, then returns to the log in with a note and no session', async () => {
      await openForm();
      recover(CODE, 'a new password');
      const req = http.expectOne(url);
      expect(req.request.body).toEqual({ code: CODE, new: 'a new password' });
      req.flush(null, noContent);
      harness.detectChanges();
      expect(root().querySelector('h1')?.textContent?.trim()).toBe('Log in');
      expect(status()).toBe('Password changed. Every login has ended. Log in with the new password.');
      expect(TestBed.inject(AuthService).loggedIn()).toBe(false);
      http.expectNone('/api/auth/login');
    });

    it('forgets the code and the new password once they are used', async () => {
      await openForm();
      recover();
      http.expectOne(url).flush(null, noContent);
      harness.detectChanges();
      button('Use a recovery code')!.click();
      harness.detectChanges();
      expect(field('recovery-code').value).toBe('');
      expect(field('recovery-new').value).toBe('');
      expect(field('recovery-new-again').value).toBe('');
    });

    it('drops the note when you try to log in again', async () => {
      await openForm();
      recover();
      http.expectOne(url).flush(null, noContent);
      harness.detectChanges();
      await submit('x');
      http.expectOne('/api/auth/login').flush({ detail: 'Wrong password.' }, wrong);
      harness.detectChanges();
      expect(status()).toBeUndefined();
    });

    it('shows the reason for a wrong code and keeps what was typed so a slip can be fixed', async () => {
      await openForm();
      recover();
      http.expectOne(url).flush({ detail: 'Wrong recovery code, or none is turned on.' }, wrong);
      harness.detectChanges();
      expect(alert()).toBe('Wrong recovery code, or none is turned on.');
      expect(field('recovery-code').value).toBe(CODE);
      expect(field('recovery-new').value).toBe('a new password');
      expect(submitButton().disabled).toBe(false);
    });

    it('blocks another try for the wait the API asks for, then allows it', async () => {
      vi.useFakeTimers();
      await openForm();
      recover();
      http
        .expectOne(url)
        .flush(
          { detail: 'Wrong recovery code. Too many attempts: try again in 30 seconds.' },
          { ...wrong, headers: { 'Retry-After': '30' } },
        );
      harness.detectChanges();
      expect(submitButton().disabled).toBe(true);
      vi.advanceTimersByTime(30_000);
      harness.detectChanges();
      expect(submitButton().disabled).toBe(false);
    });

    it('shows a lockout that is already running, and the password form waits for the same time', async () => {
      vi.useFakeTimers();
      await openForm();
      recover();
      http
        .expectOne(url)
        .flush(
          { detail: 'Too many attempts. Try again in 30 seconds.' },
          { status: 429, statusText: 'Too Many Requests', headers: { 'Retry-After': '30' } },
        );
      harness.detectChanges();
      expect(alert()).toBe('Too many attempts. Try again in 30 seconds.');
      button('Back to log in')!.click();
      harness.detectChanges();
      expect(submitButton().disabled).toBe(true);
      vi.advanceTimersByTime(30_000);
      harness.detectChanges();
      expect(submitButton().disabled).toBe(false);
    });

    it('carries a wait from wrong passwords over to the code form', async () => {
      await open();
      await submit('again');
      http.expectOne('/api/auth/login').flush(
        { detail: 'Too many attempts. Try again in 30 seconds.' },
        { status: 429, statusText: 'Too Many Requests', headers: { 'Retry-After': '30' } },
      );
      harness.detectChanges();
      button('Use a recovery code')!.click();
      harness.detectChanges();
      expect(submitButton().disabled).toBe(true);
    });

    it("shows the API's reason for a refused new password, and keeps what was typed", async () => {
      await openForm();
      recover();
      http.expectOne(url).flush({ detail: 'Use 12 to 256 characters.' }, { status: 400, statusText: 'Bad Request' });
      harness.detectChanges();
      expect(alert()).toBe('Use 12 to 256 characters.');
      expect(field('recovery-code').value).toBe(CODE);
    });

    it('says so when the API cannot be reached', async () => {
      await openForm();
      recover();
      http.expectOne(url).error(new ProgressEvent('error'), { status: 0 });
      harness.detectChanges();
      expect(alert()).toContain('Could not reach the local API');
    });
  });

  describe('Forgot your password?', () => {
    const fold = () => root().querySelector<HTMLDetailsElement>('details.fold')!;
    const summary = () => fold().querySelector('summary')!;
    const words = () => fold().textContent?.replace(/\s+/g, ' ') ?? '';

    it('is a closed fold whose first child is its summary, so Tab reaches it and Enter or Space opens it', async () => {
      await open();
      expect(fold().open).toBe(false);
      expect(fold().firstElementChild).toBe(summary());
      expect(summary().textContent?.trim()).toBe('Forgot your password?');
      expect(summary().hasAttribute('tabindex')).toBe(false);
    });

    it('opens when the summary is activated, which is what Enter and Space do on it', async () => {
      await open();
      summary().click();
      await new Promise((resolve) => setTimeout(resolve));
      expect(fold().open).toBe(true);
    });

    it('comes after the form, so Tab reaches the password and the button first', async () => {
      await open();
      const form = root().querySelector('form')!;
      expect(form.compareDocumentPosition(fold()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it('gives the reset steps in order, ending with logging in again', async () => {
      await open();
      const steps = [...fold().querySelectorAll('ol > li')].map((li) => li.textContent?.replace(/\s+/g, ' ').trim());
      expect(steps.length).toBe(5);
      expect(steps[0]).toContain('Stop the app');
      expect(steps[1]).toContain('backend folder');
      expect(steps[2]).toContain('run');
      expect(steps[3]).toContain('twice');
      expect(steps[3]).toContain('nothing shows as you type');
      expect(steps[4]).toContain('Start the app');
    });

    it('shows the command exactly as the README gives it', async () => {
      await open();
      expect(fold().querySelector('code')?.textContent?.trim()).toBe(
        '..\\.venv\\Scripts\\python -m app.tools.reset_password',
      );
    });

    it('says what is kept and what ends', async () => {
      await open();
      expect(words()).toContain('Your accounts, imports and transactions are not touched');
      expect(words()).toContain('Every login ends');
    });
  });
});
