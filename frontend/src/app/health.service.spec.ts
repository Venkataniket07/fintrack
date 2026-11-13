import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { HealthService } from './health.service';

describe('HealthService', () => {
  let http: HttpTestingController;
  let health: HealthService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    health = TestBed.inject(HealthService);
  });

  afterEach(() => http.verify());

  it('is ok, with the version, when the API says ok', () => {
    health.check();
    http.expectOne('/api/health').flush({ status: 'ok', schema: 17, version: '0.1.0' });
    expect(health.status()).toBe('ok');
    expect(health.version()).toBe('0.1.0');
  });

  it('is down when the API is unavailable or cannot be reached, and keeps no version', () => {
    health.check();
    http.expectOne('/api/health').flush({ status: 'unavailable' }, { status: 503, statusText: 'Unavailable' });
    expect(health.status()).toBe('down');
    expect(health.version()).toBe('');
    health.check();
    http.expectOne('/api/health').error(new ProgressEvent('error'));
    expect(health.status()).toBe('down');
  });
});
