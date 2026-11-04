import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  TestRequest,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { App } from './app';
import { routes } from './app.routes';
import { AuthService } from './auth.service';
import { authInterceptor } from './auth.interceptor';
import { SESSION_CHANNEL } from './session-sync';
import { FakeSessionChannel } from './testing/session-channel';

// The shell is the only place that reads the logged-in signal. These pages are opened under the real shell and
// refused for want of a session, as after an idle logout: the box opens over them and nothing may disappear.
const PAGES = [
  ['/dashboard', 'Dashboard'],
  ['/transactions', 'Transactions'],
  ['/people', 'People & payees'],
  ['/accounts', 'Accounts'],
  ['/transfers', 'Transfers'],
  ['/recurring', 'Recurring'],
  ['/imports', 'Import'],
  ['/imports/history', 'Import history'],
] as const;

describe('Every page with the login box up', () => {
  let http: HttpTestingController;
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
  const unauthorized = { status: 401, statusText: 'Unauthorized' };

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter(routes),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: new FakeSessionChannel() },
      ],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthService).status.set({ password_set: true, logged_in: true });
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
  });

  // Whatever the page asked for first is refused, as the server would after the session ended.
  function refuseFirstRead(): TestRequest {
    const reads = http.match((r) => r.method === 'GET' && r.url !== '/api/health');
    expect(reads.length).toBeGreaterThan(0);
    reads[0].flush({ detail: 'Log in first.' }, unauthorized);
    return reads[0];
  }

  for (const [path, label] of PAGES) {
    it(`keeps the navigation and the ${label} page on screen while the box is up`, async () => {
      const fixture = TestBed.createComponent(App);
      fixture.detectChanges();
      await TestBed.inject(Router).navigateByUrl(path);
      await settle();
      fixture.detectChanges();
      const root = fixture.nativeElement as HTMLElement;
      const page = root.querySelector('main#main router-outlet + *');
      expect(page).not.toBeNull();

      refuseFirstRead();
      await settle();
      fixture.detectChanges();

      expect(document.querySelector('app-relogin-dialog')).not.toBeNull();
      expect(TestBed.inject(AuthService).loggedIn()).toBe(true);
      expect(root.classList.contains('bare')).toBe(false);
      expect(root.querySelectorAll('nav[aria-label="Main"] a, nav[aria-label="Set up"] a, nav[aria-label="Set up"] button').length).toBe(7);
      expect(root.querySelector('header .profile')).not.toBeNull();
      expect(root.querySelector('main#main router-outlet + *')).toBe(page);

      // Nothing of the page's other requests is answered; the test ends with them left open.
      http.match(() => true);
    });
  }
});
