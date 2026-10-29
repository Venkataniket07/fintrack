import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AuthService } from '../../auth.service';
import { SessionLimits } from '../../models/settings';
import { SESSION_CHANNEL } from '../../session-sync';
import { FakeSessionChannel } from '../../testing/session-channel';
import { SessionLimitsForm } from './session-limits';

const LIMITS: SessionLimits = {
  idle_seconds: 600,
  max_seconds: 43200,
  idle_min: 120,
  idle_max: 3600,
  max_min: 3600,
  max_max: 86400,
  idle_default: 600,
  max_default: 43200,
};

describe('Session limits on the Settings page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<SessionLimitsForm>;
  const url = '/api/settings/session';

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: new FakeSessionChannel() },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    TestBed.inject(AuthService).status.set({ password_set: true, logged_in: true });
    fixture = TestBed.createComponent(SessionLimitsForm);
    fixture.detectChanges();
  });

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const field = (id: string) => root().querySelector(`#${id}`) as HTMLInputElement;
  const saveButton = () => root().querySelector('button[type="submit"]') as HTMLButtonElement;
  const alert = () => root().querySelector('[role="alert"]')?.textContent?.replace(/\s+/g, ' ').trim();
  const status = () => root().querySelector('[role="status"]')?.textContent?.trim();

  function load(limits: SessionLimits = LIMITS) {
    http.expectOne(url).flush(limits);
    fixture.detectChanges();
  }

  function save(idleMinutes: string, limitHours: string) {
    field('idle-minutes').value = idleMinutes;
    field('limit-hours').value = limitHours;
    saveButton().click();
    fixture.detectChanges();
  }

  const unauthorized = { status: 401, statusText: 'Unauthorized' };

  it('asks the API for the limits when the page opens, and shows no fields until they arrive', () => {
    expect(root().querySelector('input')).toBeNull();
    expect(root().textContent).toContain('Loading');
    load();
    expect(root().querySelector('input')).not.toBeNull();
  });

  it('shows the idle limit in minutes and the absolute limit in hours, with the ranges the API gave', () => {
    load();
    expect(field('idle-minutes').value).toBe('10');
    expect(field('idle-minutes').min).toBe('2');
    expect(field('idle-minutes').max).toBe('60');
    expect(field('limit-hours').value).toBe('12');
    expect(field('limit-hours').min).toBe('1');
    expect(field('limit-hours').max).toBe('24');
    const labels = [...root().querySelectorAll('label')].map((l) => l.textContent?.trim());
    expect(labels).toEqual(['Idle limit (minutes)', 'Absolute limit (hours)']);
    expect(root().textContent).toContain('2 to 60 minutes');
    expect(root().textContent).toContain('1 to 24 hours');
    expect(root().textContent).toContain('The defaults are 10 minutes and 12 hours.');
  });

  it('shows what is in force when it is not the default', () => {
    load({ ...LIMITS, idle_seconds: 1800, max_seconds: 7200 });
    expect(field('idle-minutes').value).toBe('30');
    expect(field('limit-hours').value).toBe('2');
  });

  it('says so when the limits cannot be read, and Retry reads them again', () => {
    http.expectOne(url).flush('down', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();
    expect(alert()).toContain('Could not read the session limits');
    (root().querySelector('[role="alert"] button') as HTMLButtonElement).click();
    load();
    expect(field('idle-minutes').value).toBe('10');
  });

  it('saves both in seconds, says so, and asks the status so this tab times itself by the new limit', () => {
    load();
    save('5', '2');
    const req = http.expectOne(url);
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toEqual({ idle_seconds: 300, max_seconds: 7200 });
    req.flush({ ...LIMITS, idle_seconds: 300, max_seconds: 7200 });
    http.expectOne('/api/auth/status').flush({
      password_set: true,
      logged_in: true,
      idle_seconds_left: 300,
      session_seconds_left: 7000,
      idle_limit_seconds: 300,
    });
    fixture.detectChanges();
    expect(status()).toBe('Saved. Logins that are already open follow the new limits.');
    expect(TestBed.inject(AuthService).status()?.idle_limit_seconds).toBe(300);
  });

  it('forgets the saved message when you change a value again', () => {
    load();
    save('5', '2');
    http.expectOne(url).flush({ ...LIMITS, idle_seconds: 300, max_seconds: 7200 });
    http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: true });
    fixture.detectChanges();
    save('', '2');
    expect(status()).toBeUndefined();
  });

  it.each([
    ['1', '12', 'The idle limit must be 2 to 60 minutes.'],
    ['61', '12', 'The idle limit must be 2 to 60 minutes.'],
    ['2.5', '12', 'The idle limit must be 2 to 60 minutes.'],
    ['', '12', 'The idle limit must be 2 to 60 minutes.'],
    ['10', '0', 'The absolute limit must be 1 to 24 hours.'],
    ['10', '25', 'The absolute limit must be 1 to 24 hours.'],
    ['10', 'abc', 'The absolute limit must be 1 to 24 hours.'],
  ])('refuses %s minutes and %s hours without asking the API', (idle, hours, message) => {
    load();
    save(idle, hours);
    expect(alert()).toBe(message);
    http.expectNone(url);
  });

  it("shows the API's reason when it refuses, and keeps what was typed", () => {
    load();
    save('5', '2');
    http
      .expectOne(url)
      .flush({ detail: 'The idle limit must be 2 to 60 minutes.' }, { status: 400, statusText: 'Bad Request' });
    fixture.detectChanges();
    expect(alert()).toBe('The idle limit must be 2 to 60 minutes.');
    expect(field('idle-minutes').value).toBe('5');
    expect(field('limit-hours').value).toBe('2');
    expect(saveButton().disabled).toBe(false);
  });

  it('says so when the API cannot be reached', () => {
    load();
    save('5', '2');
    http.expectOne(url).error(new ProgressEvent('error'), { status: 0 });
    fixture.detectChanges();
    expect(alert()).toContain('Could not reach the local API');
  });

  describe('when the session ended under the save', () => {
    it('says Not saved, keeps the typed values and sends them once more on Retry, only then', () => {
      load();
      save('5', '2');
      http.expectOne(url).flush({ detail: 'Log in to continue.' }, unauthorized);
      fixture.detectChanges();
      expect(alert()).toBe('Not saved · Retry');
      expect(field('idle-minutes').value).toBe('5');
      expect(field('limit-hours').value).toBe('2');
      http.expectNone(url);
      (root().querySelector('[role="alert"] button') as HTMLButtonElement).click();
      fixture.detectChanges();
      const again = http.expectOne(url);
      expect(again.request.body).toEqual({ idle_seconds: 300, max_seconds: 7200 });
      again.flush({ ...LIMITS, idle_seconds: 300, max_seconds: 7200 });
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: true });
    });
  });
});
