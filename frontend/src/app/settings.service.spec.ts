import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { SessionLimits } from './models/settings';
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
});
