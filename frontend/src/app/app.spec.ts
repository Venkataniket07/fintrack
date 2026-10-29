import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { App } from './app';
import { AuthService } from './auth.service';
import { routes } from './app.routes';
import { ReloginService } from './relogin';
import { SessionClock } from './session-clock';
import { SESSION_CHANNEL } from './session-sync';
import { FakeSessionChannel } from './testing/session-channel';

describe('App shell', () => {
  let http: HttpTestingController;
  let channel: FakeSessionChannel;

  beforeEach(async () => {
    channel = new FakeSessionChannel();
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter(routes),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: channel },
      ],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthService).status.set({ password_set: true, logged_in: true });
  });

  function render() {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    return fixture;
  }

  it('renders all nine nav links in a labelled nav', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelector('nav')?.getAttribute('aria-label')).toBe('Main');
    const links = [...root.querySelectorAll('nav a')];
    expect(links.map((a) => a.textContent?.trim())).toEqual([
      'Dashboard', 'Transactions', 'People & payees', 'Accounts', 'Transfers', 'Recurring', 'Import', 'Backup', 'Settings',
    ]);
    http.expectOne('/api/health');
  });

  it('offers a skip link to the main content', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelector('.skip')?.getAttribute('href')).toBe('#main');
    expect(root.querySelector('main#main')).not.toBeNull();
    http.expectOne('/api/health');
  });

  it('shows API: ok when the health check succeeds', async () => {
    const fixture = render();
    http.expectOne('/api/health').flush({ status: 'ok' });
    fixture.detectChanges();
    const chip = (fixture.nativeElement as HTMLElement).querySelector('.api-status');
    expect(chip?.textContent).toContain('API: ok');
  });

  it('shows API: down when the health check fails', async () => {
    const fixture = render();
    http.expectOne('/api/health').flush('err', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    const chip = (fixture.nativeElement as HTMLElement).querySelector('.api-status');
    expect(chip?.textContent).toContain('API: down');
    expect(chip?.classList.contains('down')).toBe(true);
  });

  describe('rules file banner', () => {
    const banner = (fixture: { nativeElement: unknown }) =>
      (fixture.nativeElement as HTMLElement).querySelector('.rules-banner');

    it('shows the file, line and reason on every page until it is fixed', () => {
      const fixture = render();
      http.expectOne('/api/health');
      http.expectOne('/api/categories/problem').flush({
        problem: { file: 'categories.yaml', line: 42, detail: "unknown kind 'spend'", text: "categories.yaml has a problem on line 42: unknown kind 'spend'" },
      });
      fixture.detectChanges();
      expect(banner(fixture)?.getAttribute('role')).toBe('alert');
      const text = banner(fixture)?.textContent ?? '';
      expect(text).toContain("categories.yaml has a problem on line 42: unknown kind 'spend'");
      expect(text).toContain('new rows stay uncategorised');
      expect(text).toContain('restart');
    });

    it('shows nothing when the file is fine', () => {
      const fixture = render();
      http.expectOne('/api/health');
      http.expectOne('/api/categories/problem').flush({ problem: null });
      fixture.detectChanges();
      expect(banner(fixture)).toBeNull();
    });

    it('does not ask while logged out', () => {
      TestBed.inject(AuthService).expire();
      const fixture = render();
      http.expectOne('/api/health');
      http.expectNone('/api/categories/problem');
      expect(banner(fixture)).toBeNull();
    });
  });

  it('shows no navigation, only the page, while logged out', () => {
    TestBed.inject(AuthService).expire();
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelector('nav')).toBeNull();
    expect(root.querySelector('main#main')).not.toBeNull();
    http.expectOne('/api/health');
  });

  describe('another tab', () => {
    const url = () => TestBed.inject(Router).url;

    it('logging out there logs this tab out and shows the login, remembering the page', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      await TestBed.inject(Router).navigateByUrl('/transfers');
      channel.receive('logout');
      await new Promise((resolve) => setTimeout(resolve));
      // The login route's guard asks the API where things stand; nothing is asked before that.
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      await fixture.whenStable();
      expect(TestBed.inject(AuthService).loggedIn()).toBe(false);
      expect(url()).toBe('/login?next=%2Ftransfers');
    });

    it('logging in there takes this tab, waiting on the login page, to the page it wanted', async () => {
      TestBed.inject(AuthService).expire();
      const fixture = render();
      http.expectOne('/api/health');
      const nav = TestBed.inject(Router).navigateByUrl('/login?next=%2Fbackup');
      await new Promise((resolve) => setTimeout(resolve));
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      await nav;
      channel.receive('login');
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: true });
      await fixture.whenStable();
      expect(TestBed.inject(AuthService).loggedIn()).toBe(true);
      expect(url()).toBe('/backup');
    });

    it('does not take their word for a login: the API says whether this tab has a session', async () => {
      TestBed.inject(AuthService).expire();
      const fixture = render();
      http.expectOne('/api/health');
      channel.receive('login');
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      await fixture.whenStable();
      expect(TestBed.inject(AuthService).loggedIn()).toBe(false);
    });

    it('closes the login box over the page when the other tab logs out, and the reads fail', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      const answers: boolean[] = [];
      TestBed.inject(ReloginService).ask().subscribe((ok) => answers.push(ok));
      TestBed.tick();
      expect(document.querySelector('app-relogin-dialog')).not.toBeNull();
      channel.receive('logout');
      await new Promise((resolve) => setTimeout(resolve));
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      await fixture.whenStable();
      expect(answers).toEqual([false]);
      expect(document.querySelector('app-relogin-dialog')).toBeNull();
    });

    it('leaves a tab alone when the news is no news to it', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      channel.receive('login'); // already logged in here
      http.expectNone('/api/auth/status');
      TestBed.inject(AuthService).expire();
      channel.receive('logout'); // already logged out here
      await fixture.whenStable();
      expect(url()).toBe('/');
    });
  });

  describe('a tab that wakes', () => {
    const liveStatus = {
      password_set: true,
      logged_in: true,
      idle_seconds_left: 600,
      session_seconds_left: 40000,
      idle_limit_seconds: 1800,
    };

    function setVisibility(state: 'hidden' | 'visible') {
      Object.defineProperty(document, 'visibilityState', { value: state, configurable: true });
      document.dispatchEvent(new Event('visibilitychange'));
    }

    beforeEach(() => vi.useFakeTimers({ toFake: ['Date'] }));
    afterEach(() => {
      setVisibility('visible');
      vi.useRealTimers();
    });

    it('asks the server how long is left, and takes the answer', () => {
      render();
      http.expectOne('/api/health');
      setVisibility('hidden');
      vi.setSystemTime(Date.now() + 5 * 60_000);
      setVisibility('visible');
      http.expectOne('/api/auth/status').flush(liveStatus);
      expect(TestBed.inject(SessionClock).idleSecondsLeft()).toBe(600);
    });

    it('goes to the login, remembering the page, when the session ended while it slept', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      await TestBed.inject(Router).navigateByUrl('/recurring');
      setVisibility('hidden');
      vi.setSystemTime(Date.now() + 60 * 60_000);
      setVisibility('visible');
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      await new Promise((resolve) => setTimeout(resolve));
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      await fixture.whenStable();
      expect(TestBed.inject(AuthService).loggedIn()).toBe(false);
      expect(TestBed.inject(Router).url).toBe('/login?next=%2Frecurring');
    });

    it('does not ask after a short look at another tab', () => {
      render();
      http.expectOne('/api/health');
      setVisibility('hidden');
      vi.setSystemTime(Date.now() + 5_000);
      setVisibility('visible');
      http.expectNone('/api/auth/status');
    });

    it('does not ask while logged out', () => {
      TestBed.inject(AuthService).expire();
      render();
      http.expectOne('/api/health');
      setVisibility('hidden');
      vi.setSystemTime(Date.now() + 5 * 60_000);
      setVisibility('visible');
      http.expectNone('/api/auth/status');
    });
  });

  it('starts this tab\'s idle time over when another tab has been active', () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    try {
      const auth = TestBed.inject(AuthService);
      const clock = TestBed.inject(SessionClock);
      const status = {
        password_set: true,
        logged_in: true,
        idle_seconds_left: 1800,
        session_seconds_left: 43200,
        idle_limit_seconds: 1800,
      };
      auth.status.set(status);
      clock.learn(status);
      render();
      http.expectOne('/api/health');
      vi.setSystemTime(Date.now() + 1500_000);
      expect(clock.idleSecondsLeft()).toBe(300);
      channel.receive('active');
      expect(clock.idleSecondsLeft()).toBeGreaterThan(1700);
    } finally {
      vi.useRealTimers();
    }
  });

  it('logs out from the sidebar and goes to the login', async () => {
    const fixture = render();
    http.expectOne('/api/health');
    const root = fixture.nativeElement as HTMLElement;
    const button = [...root.querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Log out');
    button?.click();
    http.expectOne('/api/auth/logout').flush(null, { status: 204, statusText: 'No Content' });
    // The login route's guard asks the API where things stand.
    await new Promise((resolve) => setTimeout(resolve));
    http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
    await fixture.whenStable();
    fixture.detectChanges();
    expect(TestBed.inject(Router).url).toBe('/login');
    expect(TestBed.inject(AuthService).loggedIn()).toBe(false);
    expect(root.querySelector('nav')).toBeNull();
  });
});
