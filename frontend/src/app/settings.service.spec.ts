import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { RecoveryState, SessionLimits } from './models/settings';
import { SettingsService } from './settings.service';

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

describe('SettingsService', () => {
  let http: HttpTestingController;
  let service: SettingsService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(SettingsService);
  });

  afterEach(() => http.verify());

  it('reads the session limits with the ranges the API allows', () => {
    let got: SessionLimits | null = null;
    service.sessionLimits().subscribe((l) => (got = l));
    const req = http.expectOne('/api/settings/session');
    expect(req.request.method).toBe('GET');
    req.flush(LIMITS);
    expect(got).toEqual(LIMITS);
  });

  it('saves both limits in seconds in one PUT', () => {
    let got: SessionLimits | null = null;
    service.saveSessionLimits(300, 7200).subscribe((l) => (got = l));
    const req = http.expectOne('/api/settings/session');
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toEqual({ idle_seconds: 300, max_seconds: 7200 });
    req.flush({ ...LIMITS, idle_seconds: 300, max_seconds: 7200 });
    expect(got).toEqual({ ...LIMITS, idle_seconds: 300, max_seconds: 7200 });
  });

  it('reads whether the recovery code is on, and since when', () => {
    let got: RecoveryState | null = null;
    service.recovery().subscribe((r) => (got = r));
    const req = http.expectOne('/api/settings/recovery');
    expect(req.request.method).toBe('GET');
    req.flush({ on: true, created_at: '2026-10-29T10:00:00+00:00' });
    expect(got).toEqual({ on: true, created_at: '2026-10-29T10:00:00+00:00' });
  });

  it('turns the recovery code on with the password and gets the code back', () => {
    let code = '';
    service.turnOnRecovery('the password').subscribe((c) => (code = c));
    const req = http.expectOne('/api/settings/recovery');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ password: 'the password' });
    req.flush({ code: 'ABCDE-FGHJK-LMNPQ-RSTUV-WXYZ2' });
    expect(code).toBe('ABCDE-FGHJK-LMNPQ-RSTUV-WXYZ2');
  });

  it('turns the recovery code off without a password', () => {
    let done = false;
    service.turnOffRecovery().subscribe(() => (done = true));
    const req = http.expectOne('/api/settings/recovery');
    expect(req.request.method).toBe('DELETE');
    req.flush(null, { status: 204, statusText: 'No Content' });
    expect(done).toBe(true);
  });
});
