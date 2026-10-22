import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { CanActivateFn, Router, RouterStateSnapshot, UrlTree, provideRouter } from '@angular/router';
import { Observable, firstValueFrom } from 'rxjs';
import { authGuard, loginGuard, setupGuard } from './auth.guard';
import { AuthService, AuthStatus } from './auth.service';

describe('auth guards', () => {
  let http: HttpTestingController;
  let auth: AuthService;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    auth = TestBed.inject(AuthService);
  });

  afterEach(() => http.verify());

  function start(guard: CanActivateFn, url: string): Promise<boolean | UrlTree> {
    const result = TestBed.runInInjectionContext(() =>
      guard({} as never, { url } as RouterStateSnapshot),
    ) as Observable<boolean | UrlTree>;
    return firstValueFrom(result);
  }

  // Runs a guard and answers its status request; `answer` null means the API is down.
  async function run(guard: CanActivateFn, answer: AuthStatus | null, url = '/accounts') {
    const done = start(guard, url);
    const req = http.expectOne('/api/auth/status');
    if (answer) req.flush(answer);
    else req.flush('down', { status: 500, statusText: 'Server Error' });
    const out = await done;
    return typeof out === 'boolean' ? out : TestBed.inject(Router).serializeUrl(out);
  }

  describe('authGuard', () => {
    it('lets a logged-in user through', async () => {
      expect(await run(authGuard, { password_set: true, logged_in: true })).toBe(true);
    });

    it('does not ask the API again once a login is known', async () => {
      auth.status.set({ password_set: true, logged_in: true });
      expect(await start(authGuard, '/x')).toBe(true);
      http.expectNone('/api/auth/status');
    });

    it('sends a user with no session to the login, remembering the page', async () => {
      expect(await run(authGuard, { password_set: true, logged_in: false }, '/accounts?x=1')).toBe(
        '/login?next=%2Faccounts%3Fx%3D1',
      );
    });

    it('sends the first run to the setup screen', async () => {
      expect(await run(authGuard, { password_set: false, logged_in: false })).toBe('/setup');
    });

    it('sends the user to the login when the API cannot be asked', async () => {
      expect(await run(authGuard, null)).toBe('/login?next=%2Faccounts');
    });
  });

  describe('loginGuard', () => {
    it('shows the login to a logged-out user', async () => {
      expect(await run(loginGuard, { password_set: true, logged_in: false })).toBe(true);
    });

    it('shows the login when the API is down, so it can say so', async () => {
      expect(await run(loginGuard, null)).toBe(true);
    });

    it('moves a logged-in user on, and the first run to the setup', async () => {
      expect(await run(loginGuard, { password_set: true, logged_in: true })).toBe('/');
      auth.status.set(null);
      expect(await run(loginGuard, { password_set: false, logged_in: false })).toBe('/setup');
    });
  });

  describe('setupGuard', () => {
    it('shows the setup only while no password is set', async () => {
      expect(await run(setupGuard, { password_set: false, logged_in: false })).toBe(true);
    });

    it('sends everyone else away', async () => {
      expect(await run(setupGuard, { password_set: true, logged_in: false })).toBe('/login');
      auth.status.set(null);
      expect(await run(setupGuard, { password_set: true, logged_in: true })).toBe('/');
    });
  });
});
