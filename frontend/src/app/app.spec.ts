import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { App } from './app';
import { AuthService } from './auth.service';
import { routes } from './app.routes';

describe('App shell', () => {
  let http: HttpTestingController;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [provideRouter(routes), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthService).status.set({ password_set: true, logged_in: true });
  });

  function render() {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    return fixture;
  }

  it('renders all eight nav links in a labelled nav', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelector('nav')?.getAttribute('aria-label')).toBe('Main');
    const links = [...root.querySelectorAll('nav a')];
    expect(links.map((a) => a.textContent?.trim())).toEqual([
      'Dashboard', 'Transactions', 'People & payees', 'Accounts', 'Transfers', 'Recurring', 'Import', 'Backup',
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
