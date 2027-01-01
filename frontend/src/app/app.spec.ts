import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { By } from '@angular/platform-browser';
import { Router, provideRouter } from '@angular/router';
import { App } from './app';
import { AuthService } from './auth.service';
import { routes } from './app.routes';
import { ImportsService } from './imports.service';
import { ReloginService } from './relogin';
import { ImportLauncher } from './shared/open-import';
import { SessionClock } from './session-clock';
import { SessionWarning } from './session-warning';
import { SESSION_CHANNEL } from './session-sync';
import { buttonIn, tick } from './testing/dialog-helpers';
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

  // The accessible name of each link; the tooltip repeats it for the eye.
  const names = (nav: Element | null | undefined) =>
    [...(nav?.querySelectorAll('a') ?? [])].map((a) => a.querySelector('.sr-only')?.textContent?.trim());

  it('lists Overview and four pages, a divider and the three set-up pages in the rail', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    const nav = root.querySelector('app-rail nav[aria-label="Main"]');
    expect(names(nav)).toEqual([
      'Overview', 'Transactions', 'Recurring', 'Transfers', 'People', 'Accounts', 'Rules', 'Jobs',
    ]);
    expect([...nav!.querySelectorAll('a')].map((a) => a.getAttribute('href'))).toEqual([
      '/dashboard', '/transactions', '/recurring', '/transfers', '/people', '/accounts', '/rules', '/jobs',
    ]);
    expect(nav!.querySelectorAll('.sep').length).toBe(1);
    http.expectOne('/api/health');
  });

  it('shows the rail tooltips as text for the eye only, and the name once to a screen reader', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    const first = root.querySelector('app-rail nav a')!;
    expect(first.querySelector('.tip')?.getAttribute('aria-hidden')).toBe('true');
    expect(first.querySelector('.tip')?.textContent).toBe('Overview');
    http.expectOne('/api/health');
  });

  it('puts Overview, Transactions and Rules in the bottom bar, then a More button that opens a dialog', () => {
    const fixture = render();
    const bar = (fixture.nativeElement as HTMLElement).querySelector('nav.tabs')!;
    expect([...bar.querySelectorAll('a')].map((a) => a.textContent?.trim())).toEqual(['Overview', 'Transactions', 'Rules']);
    const more = bar.querySelector('button')!;
    expect(more.textContent?.trim()).toBe('More');
    expect(more.getAttribute('aria-haspopup')).toBe('dialog');
    expect(more.getAttribute('aria-expanded')).toBe('false');
    http.expectOne('/api/health');
  });

  it('marks the page on screen in the rail and the bottom bar', async () => {
    const fixture = render();
    http.expectOne('/api/health');
    await TestBed.inject(Router).navigateByUrl('/rules/history');
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    const current = (sel: string) =>
      [...root.querySelectorAll(sel)].filter((a) => a.getAttribute('aria-current') === 'page').map((a) => a.getAttribute('href'));
    expect(current('app-rail nav a')).toEqual(['/rules']);
    expect(current('nav.tabs a')).toEqual(['/rules']);
    expect(root.querySelector('.page-title')?.textContent).toBe('Rules');
    http.match(() => true);
  });

  it('opens the Import popup from the top bar, as a popup over the page and not a page of its own', () => {
    const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
    const fixture = render();
    http.expectOne('/api/health');
    (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('header button.import')!.click();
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
    expect(root.querySelector('app-rail')).toBeNull();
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

  it('has a logo in the rail and in the phone top bar, both going to the Dashboard', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    for (const logo of [root.querySelector('app-rail .mark'), root.querySelector('header .mark')]) {
      expect(logo?.getAttribute('aria-label')).toBe('FinTrack, Overview');
      expect(logo?.getAttribute('href')).toBe('/');
    }
    http.expectOne('/api/health');
  });

  describe('waiting counts', () => {
    const link = (root: HTMLElement, label: string) =>
      [...root.querySelectorAll('app-rail nav a')].find((a) => a.querySelector('.sr-only')?.textContent?.trim() === label)!;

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
      expect(box(root).placeholder).toBe('Search payee or note…');
      expect(root.querySelector('header [role="search"] label')?.textContent).toContain('Search transactions');
      http.expectOne('/api/health');
    });

    it('opens Transactions with the words typed when Enter is pressed', () => {
      expect(search('  chai  ')).toHaveBeenCalledWith(['/transactions'], { queryParams: { q: 'chai' } });
    });

    it('does nothing for blank text', () => {
      expect(search('   ')).not.toHaveBeenCalled();
    });

    it('takes focus on Ctrl K, until there is a command menu', async () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      document.body.appendChild(root);
      const press = new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true, cancelable: true });
      document.dispatchEvent(press);
      fixture.detectChanges();
      await fixture.whenStable();
      expect(press.defaultPrevented).toBe(true);
      expect(document.activeElement).toBe(box(root));
      root.remove();
      http.expectOne('/api/health');
    });

    it('opens from the search button on a phone, and closes again on Escape', () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      const top = root.querySelector('header.top')!;
      root.querySelector<HTMLButtonElement>('header .search-btn')!.click();
      fixture.detectChanges();
      expect(top.classList.contains('searching')).toBe(true);
      root.querySelector('header [role="search"]')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      fixture.detectChanges();
      expect(top.classList.contains('searching')).toBe(false);
      http.expectOne('/api/health');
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
        // The popup's code loads on first use. In a full run the first import of it was seen to take 1.5 s on a busy
        // machine, past the 1 s default of waitFor; when the wait gave up, the load finished after the test was torn down
        // and the popup's `Dialog.open` threw NG0205 in whichever test ran next.
        await vi.waitFor(() => expect(popup()).not.toBeNull(), { timeout: 10_000 });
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

      it('has no Back up now button in the sidebar: backups are in Settings', () => {
        const fixture = render();
        const root = fixture.nativeElement as HTMLElement;
        const labels = [...root.querySelectorAll('nav button')].map((b) => b.textContent?.trim());
        expect(labels).not.toContain('Back up now');
        http.expectOne('/api/health');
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

  describe('More sheet for narrow screens', () => {
    const moreButton = (root: HTMLElement) => root.querySelector<HTMLButtonElement>('nav.tabs button')!;
    const sheet = () => document.querySelector('app-nav-sheet');
    const item = (label: string) =>
      [...sheet()!.querySelectorAll<HTMLElement>('a, button.item')].find((e) => e.textContent?.includes(label))!;

    afterEach(() => sheet()?.closest('.cdk-overlay-pane')?.remove());

    it('opens a dialog with the pages the bottom bar has no room for, then the account actions, in order', () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      moreButton(root).click();
      tick();
      expect(sheet()?.closest('[role="dialog"]')?.getAttribute('aria-label')).toBe('More');
      expect([...sheet()!.querySelectorAll('a')].map((a) => a.textContent?.trim())).toEqual([
        'Recurring', 'Transfers', 'People', 'Accounts', 'Jobs',
      ]);
      expect([...sheet()!.querySelectorAll('button.item')].map((b) => b.textContent?.trim())).toEqual([
        'Import statement', 'Settings', 'Log out',
      ]);
      http.expectOne('/api/health');
    });

    it('shows the count of suggestions waiting beside a page, with the words for a screen reader', () => {
      const fixture = render();
      http.expectOne('/api/waiting').flush({ recurring: 3, transfers: 0, people: 0 });
      http.expectOne('/api/health');
      moreButton(fixture.nativeElement as HTMLElement).click();
      tick();
      expect(item('Recurring').querySelector('.cnt')?.textContent?.trim()).toBe('3');
      expect(item('Recurring').textContent).toContain('waiting for a decision');
      expect(item('Transfers').querySelector('.cnt')).toBeNull();
    });

    it('closes on Escape and returns focus to the More button', async () => {
      const fixture = render();
      const root = fixture.nativeElement as HTMLElement;
      document.body.appendChild(root);
      root.querySelector<HTMLElement>('nav.tabs')!.style.display = 'grid'; // jsdom ignores the media query that shows it, and cannot focus a hidden button
      moreButton(root).focus();
      moreButton(root).click();
      tick();
      expect(moreButton(root).getAttribute('aria-expanded')).toBe('true');
      // The CDK reads the key code, not the key name.
      sheet()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27, bubbles: true }));
      tick();
      await fixture.whenStable();
      await new Promise((resolve) => setTimeout(resolve));
      expect(sheet()).toBeNull();
      expect(moreButton(root).getAttribute('aria-expanded')).toBe('false');
      expect(document.activeElement).toBe(moreButton(root));
      root.remove();
      http.expectOne('/api/health');
    });

    it('closes when a page is chosen and goes to it', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      moreButton(fixture.nativeElement as HTMLElement).click();
      tick();
      item('Transfers').click();
      await fixture.whenStable();
      tick();
      expect(TestBed.inject(Router).url).toBe('/transfers');
      expect(sheet()).toBeNull();
    });

    it('opens the Import popup from the sheet once it has closed', () => {
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      const fixture = render();
      http.expectOne('/api/health');
      moreButton(fixture.nativeElement as HTMLElement).click();
      tick();
      item('Import statement').click();
      tick();
      expect(sheet()).toBeNull();
      expect(opens).toHaveBeenCalledTimes(1);
    });

    it('logs out from the sheet', () => {
      const logout = vi.spyOn(TestBed.inject(AuthService), 'logout').mockReturnValue(of(undefined));
      vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
      const fixture = render();
      http.expectOne('/api/health');
      moreButton(fixture.nativeElement as HTMLElement).click();
      tick();
      item('Log out').click();
      tick();
      expect(sheet()).toBeNull();
      expect(logout).toHaveBeenCalledTimes(1);
    });

    it('still shows whether the local API answers, and checks again when pressed', () => {
      const fixture = render();
      http.expectOne('/api/health').flush({ status: 'ok' });
      moreButton(fixture.nativeElement as HTMLElement).click();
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

  describe('focus', () => {
    const main = (root: HTMLElement) => root.querySelector<HTMLElement>('main#main')!;
    const moreButton = (root: HTMLElement) => root.querySelector<HTMLButtonElement>('nav.tabs button')!;
    const sheet = () => document.querySelector('app-nav-sheet');

    it('moves to main when the skip link is used, and neither reloads nor changes the address', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      await TestBed.inject(Router).navigateByUrl('/transactions');
      await fixture.whenStable();
      const root = fixture.nativeElement as HTMLElement;
      const click = new MouseEvent('click', { bubbles: true, cancelable: true });
      root.querySelector('.skip')!.dispatchEvent(click);
      // A default left alone would follow "#main" against <base href="/"> and load the Overview.
      expect(click.defaultPrevented).toBe(true);
      expect(document.activeElement).toBe(main(root));
      expect(TestBed.inject(Router).url).toBe('/transactions');
    });

    it('puts a keyboard in the page before the bottom bar', () => {
      const fixture = render();
      http.expectOne('/api/health');
      const root = fixture.nativeElement as HTMLElement;
      const after = root.querySelector('main#main')!.compareDocumentPosition(root.querySelector('nav.tabs')!);
      expect(after & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it('moves to main on a new page, not on the first page or when only the query changes', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      const router = TestBed.inject(Router);
      const root = fixture.nativeElement as HTMLElement;
      const button = document.createElement('button');
      document.body.append(button);
      try {
        await router.navigateByUrl('/transactions');
        await fixture.whenStable();
        tick();
        // The first page of a visit keeps the browser's own start.
        button.focus();
        await router.navigateByUrl('/transactions?q=rent');
        await fixture.whenStable();
        tick();
        expect(document.activeElement).toBe(button);

        await router.navigateByUrl('/rules');
        await fixture.whenStable();
        tick();
        expect(document.activeElement).toBe(main(root));
      } finally {
        button.remove();
      }
    });

    it('leaves focus in a dialog that is open when the page changes', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      const router = TestBed.inject(Router);
      await router.navigateByUrl('/transactions');
      await fixture.whenStable();
      moreButton(fixture.nativeElement as HTMLElement).click();
      tick();
      const inside = document.activeElement;
      expect(sheet()).not.toBeNull();
      await router.navigateByUrl('/rules');
      await fixture.whenStable();
      tick();
      expect(document.activeElement).toBe(inside);
    });
  });

  it('shows API: ok when the health check succeeds', async () => {
    const fixture = render();
    http.expectOne('/api/health').flush({ status: 'ok' });
    fixture.detectChanges();
    const chip = (fixture.nativeElement as HTMLElement).querySelector('app-rail .api-status');
    expect(chip?.textContent).toContain('API ok');
  });

  it('shows API: down when the health check fails', async () => {
    const fixture = render();
    http.expectOne('/api/health').flush('err', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    const chip = (fixture.nativeElement as HTMLElement).querySelector('app-rail .api-status');
    expect(chip?.textContent).toContain('API down');
    expect(chip?.classList.contains('down')).toBe(true);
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

  describe('Stay logged in, found expired', () => {
    it('opens the login box over the page and puts focus on main once the person is back in', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      const router = TestBed.inject(Router);
      await router.navigateByUrl('/recurring');
      await fixture.whenStable();
      const root = fixture.nativeElement as HTMLElement;
      // What the warning's button leaves behind: the box remembers the focused element, which is then removed.
      const stay = document.createElement('button');
      document.body.append(stay);
      stay.focus();
      // The status the warning's request has just learned.
      TestBed.inject(AuthService).status.set({ password_set: true, logged_in: false });
      fixture.debugElement.query(By.directive(SessionWarning)).componentInstance.expired.emit();
      fixture.detectChanges();
      tick();
      stay.remove();
      expect(document.querySelector('app-relogin-dialog')).not.toBeNull();
      expect(router.url).toBe('/recurring');
      expect(root.classList.contains('bare')).toBe(false);
      expect(TestBed.inject(AuthService).loggedIn()).toBe(true);

      document.querySelector<HTMLInputElement>('#relogin-password')!.value = 'correct horse';
      buttonIn(document.body, 'Log in')!.click();
      http.expectOne('/api/auth/login').flush({ password_set: true, logged_in: true });
      tick();
      expect(document.querySelector('app-relogin-dialog')).toBeNull();
      expect(document.activeElement).toBe(root.querySelector('main#main'));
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

    it('opens the login box over the page, which stays, when the session ended while it slept', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      const router = TestBed.inject(Router);
      await router.navigateByUrl('/recurring');
      await fixture.whenStable();
      setVisibility('hidden');
      vi.setSystemTime(Date.now() + 60 * 60_000);
      setVisibility('visible');
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      fixture.detectChanges();
      tick();
      const root = fixture.nativeElement as HTMLElement;
      expect(document.querySelector('app-relogin-dialog')).not.toBeNull();
      expect(router.url).toBe('/recurring');
      expect(root.querySelector('header .profile')).not.toBeNull();
      expect(root.classList.contains('bare')).toBe(false);
      TestBed.inject(Dialog).closeAll();
    });

    it('goes on to the login page, remembering the page, when that is chosen in the box', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      await TestBed.inject(Router).navigateByUrl('/recurring');
      setVisibility('hidden');
      vi.setSystemTime(Date.now() + 60 * 60_000);
      setVisibility('visible');
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      fixture.detectChanges();
      tick();
      buttonIn(document.body, 'Go to the login page')!.click();
      await new Promise((resolve) => setTimeout(resolve));
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      await fixture.whenStable();
      expect(TestBed.inject(AuthService).loggedIn()).toBe(false);
      expect(TestBed.inject(Router).url).toBe('/login?next=%2Frecurring');
    });

    it('closes the box and carries on when the person logs in again', async () => {
      const fixture = render();
      http.expectOne('/api/health');
      await TestBed.inject(Router).navigateByUrl('/recurring');
      await fixture.whenStable();
      setVisibility('hidden');
      vi.setSystemTime(Date.now() + 60 * 60_000);
      setVisibility('visible');
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      fixture.detectChanges();
      tick();
      const input = document.querySelector<HTMLInputElement>('#relogin-password')!;
      input.value = 'correct horse';
      buttonIn(document.body, 'Log in')!.click();
      http.expectOne('/api/auth/login').flush(liveStatus);
      tick();
      expect(document.querySelector('app-relogin-dialog')).toBeNull();
      expect(TestBed.inject(AuthService).loggedIn()).toBe(true);
      expect(TestBed.inject(Router).url).toBe('/recurring');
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
