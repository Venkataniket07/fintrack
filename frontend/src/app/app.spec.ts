import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { App } from './app';
import { routes } from './app.routes';

describe('App shell', () => {
  let http: HttpTestingController;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [provideRouter(routes), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
  });

  function render() {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    return fixture;
  }

  it('renders all seven nav links in a labelled nav', () => {
    const fixture = render();
    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelector('nav')?.getAttribute('aria-label')).toBe('Main');
    const links = [...root.querySelectorAll('nav a')];
    expect(links.map((a) => a.textContent?.trim())).toEqual([
      'Dashboard', 'Transactions', 'People & payees', 'Accounts', 'Transfers', 'Recurring', 'Import',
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
});
