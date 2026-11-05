import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { App } from './app';
import { AuthService } from './auth.service';
import { routes } from './app.routes';
import { ImportsService } from './imports.service';
import { ReloginService } from './relogin';
import { ImportLauncher } from './shared/open-import';
import { SessionClock } from './session-clock';
import { SESSION_CHANNEL } from './session-sync';
import { tick } from './testing/dialog-helpers';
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

  const names = (nav: Element | null | undefined) =>
    [...(nav?.querySelectorAll('a') ?? [])].map((a) => a.textContent?.trim());

  it('lists the four pages and the set-up items in two labelled navs, with no Dashboard item', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    const navs = [...root.querySelectorAll('nav')];
    expect(navs.map((n) => n.getAttribute('aria-label'))).toEqual(['Main', 'Set up']);
    expect(names(navs[0])).toEqual(['Transactions', 'Recurring', 'Transfers', 'People']);
    expect(names(navs[1])).toEqual(['Accounts']);
    expect([...navs[1].querySelectorAll('button')].map((b) => b.textContent?.trim())).toEqual([
      'Import a statement',
      'Back up now',
    ]);
    http.expectOne('/api/health');
  });

  it('sends each set-up link to the page that does the job', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    const hrefs = [...root.querySelectorAll('nav[aria-label="Set up"] a')].map((a) => a.getAttribute('href'));
    expect(hrefs).toEqual(['/accounts']);
    http.expectOne('/api/health');
  });

  it('opens the Import popup from the sidebar, as a popup over the page and not a page of its own', () => {
    const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
    const fixture = render();
    http.expectOne('/api/health');
    [...(fixture.nativeElement as HTMLElement).querySelectorAll<HTMLButtonElement>('nav[aria-label="Set up"] button')]
      .find((b) => b.textContent?.trim() === 'Import a statement')!
      .click();
    expect(opens).toHaveBeenCalledTimes(1);
  });

  it('builds the page on screen again once statements are imported, so it shows what they changed', async () => {
    const fixture = render();
    http.expectOne('/api/health');
    await TestBed.inject(Router).navigateByUrl('/accounts');
    fixture.detectChanges();
    const asks = () => http.match((r) => r.url === '/api/accounts').length;
    expect(asks()).toBeGreaterThan(0);
    TestBed.inject(ImportsService).imported();
    fixture.detectChanges();
    await fixture.whenStable();
    expect(asks()).toBeGreaterThan(0);
    http.match(() => true);
  });

  it('keeps one status region for the note after a save, and none while logged out', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelectorAll('app-snackbar [role="status"]').length).toBe(1);
    http.expectOne('/api/health');
    TestBed.inject(AuthService).expire();
    fixture.detectChanges();
    expect(root.querySelector('app-snackbar')).toBeNull();
  });

  it('keeps the navigation off the login page while the login is still on screen, even once the session exists', async () => {
    const auth = TestBed.inject(AuthService);
    auth.expire();
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    http.expectOne('/api/health');
    const nav = TestBed.inject(Router).navigateByUrl('/login');
    await new Promise((resolve) => setTimeout(resolve));
    http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
    await nav;
    auth.status.set({ password_set: true, logged_in: true });
    fixture.detectChanges();
    expect(root.querySelector('header.top')).toBeNull();
    expect(root.querySelector('aside.sidebar')).toBeNull();
    expect(root.classList.contains('bare')).toBe(true);
  });

  it('shows the navigation again once the page after the login is up', async () => {
    const auth = TestBed.inject(AuthService);
    auth.expire();
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    http.expectOne('/api/health');
    const nav = TestBed.inject(Router).navigateByUrl('/login');
    await new Promise((resolve) => setTimeout(resolve));
    http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
    await nav;
    auth.status.set({ password_set: true, logged_in: true });
    await TestBed.inject(Router).navigateByUrl('/accounts');
    fixture.detectChanges();
    expect(root.querySelector('header.top')).not.toBeNull();
    expect(root.classList.contains('bare')).toBe(false);
  });

  it('has a top bar whose logo goes to the Dashboard', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    const logo = root.querySelector('header .brand');
    expect(logo?.textContent).toContain('FinTrack');
    expect(logo?.getAttribute('href')).toBe('/');
    http.expectOne('/api/health');
  });

  describe('waiting counts', () => {
    const link = (root: HTMLElement, label: string) =>
      [...root.querySelectorAll('nav[aria-label="Main"] a')].find((a) => a.textContent?.includes(label))!;

    it('are asked for once logged in, and shown beside Recurring, Transfers and People only when above 0', () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      http.expectOne('/api/waiting').flush({ recurring: 3, transfers: 0, people: 2 });
      fixture.detectChanges();
      expect(link(root, 'Recurring').querySelector('.cnt')?.textContent?.trim()).toBe('3');
      expect(link(root, 'Recurring').textContent).toContain('waiting for a decision');
      expect(link(root, 'Transfers').querySelector('.cnt')).toBeNull();
      expect(link(root, 'People').querySelector('.cnt')?.textContent?.trim()).toBe('2');
      expect(link(root, 'People').textContent).toContain('waiting for a decision');
      http.expectOne('/api/health');
    });

    it('show no number beside People when no suggestion waits there', () => {
      const fixture = render();
      http.expectOne('/api/waiting').flush({ recurring: 1, transfers: 1, people: 0 });
      fixture.detectChanges();
      expect(link(fixture.nativeElement, 'People').querySelector('.cnt')).toBeNull();
      http.expectOne('/api/health');
    });

    it('are asked for again after each page change', async () => {
      const fixture = render();
      http.expectOne('/api/waiting').flush({ recurring: 0, transfers: 0, people: 0 });
      http.expectOne('/api/health');
      await TestBed.inject(Router).navigateByUrl('/accounts');
      fixture.detectChanges();
      http.expectOne('/api/waiting').flush({ recurring: 0, transfers: 1, people: 0 });
      fixture.detectChanges();
      expect(link(fixture.nativeElement, 'Transfers').querySelector('.cnt')?.textContent?.trim()).toBe('1');
    });
  });

  describe('search', () => {
    const box = (root: HTMLElement) =>
      root.querySelector<HTMLInputElement>('header [role="search"] input[type="search"]')!;

    function search(text: string) {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      const go = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
      box(root).value = text;
      box(root).dispatchEvent(new Event('input'));
      root.querySelector('header [role="search"]')!.dispatchEvent(new Event('submit', { cancelable: true }));
      http.expectOne('/api/health');
      return go;
    }

    it('is a labelled box in the top bar', () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      expect(box(root).placeholder).toBe('Search payee or note');
      expect(root.querySelector('header [role="search"] label')?.textContent).toContain('Search transactions');
      http.expectOne('/api/health');
    });

    it('opens Transactions with the words typed when Enter is pressed', () => {
      expect(search('  chai  ')).toHaveBeenCalledWith(['/transactions'], { queryParams: { q: 'chai' } });
    });

    it('does nothing for blank text', () => {
      expect(search('   ')).not.toHaveBeenCalled();
    });
  });

  describe('profile menu', () => {
    const button = (root: HTMLElement) => root.querySelector<HTMLButtonElement>('header .profile')!;

    it('is closed until the profile button is pressed, and says so', () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      expect(button(root).getAttribute('aria-haspopup')).toBe('menu');
      expect(button(root).getAttribute('aria-expanded')).toBe('false');
      expect(root.querySelector('[role="menu"]')).toBeNull();
      button(root).click();
      fixture.detectChanges();
      expect(button(root).getAttribute('aria-expanded')).toBe('true');
      const items = [...root.querySelectorAll('[role="menu"] [role="menuitem"]')].map((i) => i.textContent?.trim());
      expect(items).toEqual(['Settings', 'Log out']);
      http.expectOne('/api/health');
    });

    describe('Settings item', () => {
      const popup = () => document.querySelector('app-settings-dialog');
      const settingsItem = (root: HTMLElement) =>
        [...root.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((i) => i.textContent?.trim() === 'Settings')!;

      afterEach(() => popup()?.closest('.cdk-overlay-pane')?.remove());

      async function openSettings() {
        const fixture = render();
        const root = fixture.nativeElement as HTMLElement;
        document.body.appendChild(root);
        button(root).focus();
        button(root).click();
        fixture.detectChanges();
        settingsItem(root).click();
        // The popup's code loads on first use.
        await vi.waitFor(() => expect(popup()).not.toBeNull());
        tick();
        http.expectOne('/api/health');
        return { fixture, root };
      }

      it('closes the menu and opens the Settings popup with its four areas', async () => {
        const { fixture, root } = await openSettings();
        fixture.detectChanges();
        expect(root.querySelector('[role="menu"]')).toBeNull();
        expect(popup()?.closest('[role="dialog"]')).not.toBeNull();
        expect(popup()?.querySelector('#dialog-frame-title')?.textContent?.trim()).toBe('Settings');
        const titles = [...popup()!.querySelectorAll('section h3')].map((h) => h.textContent?.trim());
        expect(titles).toEqual(['Security', 'Sessions', 'Backup & data', 'About']);
        http.match(() => true);
        root.remove();
      });

      it('opens at Backup & data from Back up now in the sidebar', async () => {
        const fixture = render();
        const root = fixture.nativeElement as HTMLElement;
        document.body.appendChild(root);
        [...root.querySelectorAll<HTMLButtonElement>('nav[aria-label="Set up"] button')]
          .find((b) => b.textContent?.trim() === 'Back up now')!
          .click();
        await vi.waitFor(() => expect(popup()).not.toBeNull());
        tick();
        http.expectOne('/api/health');
        const current = popup()!.querySelector('nav[aria-label="Settings areas"] [aria-current="page"]');
        expect(current?.textContent?.trim()).toBe('Backup & data');
        http.match(() => true);
        root.remove();
      });

      it('closes on Escape and gives focus back to the profile button', async () => {
        const { fixture, root } = await openSettings();
        http.match(() => true);
        popup()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27, bubbles: true }));
        tick();
        await fixture.whenStable();
        await new Promise((resolve) => setTimeout(resolve));
        expect(popup()).toBeNull();
        expect(document.activeElement).toBe(button(root));
        root.remove();
      });
    });

    it('closes on Escape and gives focus back to the button', () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      document.body.appendChild(root);
      button(root).click();
      fixture.detectChanges();
      root.querySelector<HTMLElement>('[role="menuitem"]')!.focus();
      root.querySelector('[role="menu"]')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      fixture.detectChanges();
      expect(root.querySelector('[role="menu"]')).toBeNull();
      expect(document.activeElement).toBe(button(root));
      root.remove();
      http.expectOne('/api/health');
    });

    it('closes when something else is pressed', () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      button(root).click();
      fixture.detectChanges();
      root.querySelector<HTMLElement>('main')!.click();
      fixture.detectChanges();
      expect(root.querySelector('[role="menu"]')).toBeNull();
      http.expectOne('/api/health');
    });
  });

  describe('menu sheet for narrow screens', () => {
    const menuButton = (root: HTMLElement) => root.querySelector<HTMLButtonElement>('header .menu-btn')!;
    const sheet = () => document.querySelector('app-nav-sheet');

    afterEach(() => sheet()?.closest('.cdk-overlay-pane')?.remove());

    it('opens a dialog with the same items, in order', () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      expect(menuButton(root).getAttribute('aria-label')).toBe('Open menu');
      menuButton(root).click();
      tick();
      expect(sheet()?.closest('[role="dialog"]')?.getAttribute('aria-label')).toBe('Menu');
      const sheetNames = [...sheet()!.querySelectorAll('a')].map((a) => a.textContent?.trim());
      expect(sheetNames).toEqual([
        'Transactions', 'Recurring', 'Transfers', 'People', 'Accounts',
      ]);
      expect([...sheet()!.querySelectorAll('nav[aria-label="Set up"] button')].map((b) => b.textContent?.trim())).toEqual([
        'Import a statement',
        'Back up now',
      ]);
      http.expectOne('/api/health');
    });

    it('closes on Escape and returns focus to the menu button', async () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      document.body.appendChild(root);
      menuButton(root).style.display = 'grid'; // jsdom ignores the media query that shows it, and cannot focus a hidden button
      menuButton(root).focus();
      menuButton(root).click();
      tick();
      // The CDK reads the key code, not the key name.
      sheet()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27, bubbles: true }));
      tick();
      await fixture.whenStable();
      await new Promise((resolve) => setTimeout(resolve));
      expect(sheet()).toBeNull();
      expect(document.activeElement).toBe(menuButton(root));
      root.remove();
      http.expectOne('/api/health');
    });

    it('closes when an item is chosen and goes to its page', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      menuButton(fixture.nativeElement as HTMLElement).click();
      tick();
      [...sheet()!.querySelectorAll('a')].find((a) => a.textContent?.trim() === 'Transfers')!.click();
      await fixture.whenStable();
      tick();
      expect(TestBed.inject(Router).url).toBe('/transfers');
      expect(sheet()).toBeNull();
    });

    it('still shows whether the local API answers, and checks again when pressed', () => {
      const fixture = render();
      http.expectOne('/api/health').flush({ status: 'ok' });
      menuButton(fixture.nativeElement as HTMLElement).click();
      tick();
      const chip = sheet()!.querySelector<HTMLButtonElement>('.api-status')!;
      expect(chip.textContent).toContain('API: ok');
      chip.click();
      http.expectOne('/api/health');
    });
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
      expect(text).toContain('new rows stay untagged');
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
      const nav = TestBed.inject(Router).navigateByUrl('/login?next=%2Faccounts');
      await new Promise((resolve) => setTimeout(resolve));
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      await nav;
      channel.receive('login');
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: true });
      await fixture.whenStable();
      expect(TestBed.inject(AuthService).loggedIn()).toBe(true);
      expect(url()).toBe('/accounts');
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

  it('logs out from the profile menu and goes to the login', async () => {
    const fixture = render();
    http.expectOne('/api/health');
    const root = fixture.nativeElement as HTMLElement;
    root.querySelector<HTMLButtonElement>('header .profile')!.click();
    fixture.detectChanges();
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
