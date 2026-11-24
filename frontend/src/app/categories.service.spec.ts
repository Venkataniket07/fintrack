import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { CategoriesService } from './categories.service';
import { category } from './testing/transaction-fixture';

describe('CategoriesService', () => {
  let http: HttpTestingController;
  let service: CategoriesService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(CategoriesService);
  });

  afterEach(() => http.verify());

  it('loads the categories and names a key by its label', () => {
    service.load();
    http.expectOne('/api/categories').flush([category(), category({ key: 'refund', label: 'Refund' })]);
    expect(service.categories().map((c) => c.key)).toEqual(['food', 'refund']);
    expect(service.label('refund')).toBe('Refund');
  });

  it('shows a key it does not know as it is', () => {
    expect(service.label('old_key')).toBe('old_key');
  });

  it('shows no categories after a failed load', () => {
    service.load();
    http.expectOne('/api/categories').flush('down', { status: 500, statusText: 'Server Error' });
    expect(service.categories()).toEqual([]);
  });
});
