import { DialogRef } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { StoredStatements } from './stored-statements';

describe('Stored statements', () => {
  let fixture: ComponentFixture<StoredStatements>;
  let http: HttpTestingController;
  const close = vi.fn();
  beforeEach(() => {
    close.mockClear();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: DialogRef, useValue: { close } },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(StoredStatements);
    fixture.detectChanges();
  });
  afterEach(() => http.verify());
  const root = () => fixture.nativeElement as HTMLElement;
  function submit(word: string) {
    const input = root().querySelector('input')!;
    input.value = word;
    input.dispatchEvent(new Event('input'));
    root()
      .querySelector('form')!
      .dispatchEvent(new Event('submit', { cancelable: true }));
    fixture.detectChanges();
  }
  it('requires explicit confirmation and explains that transactions stay', () => {
    expect(root().textContent).toContain('Transactions, accounts and import history stay');
    submit('yes');
    http.expectNone('/api/settings/storage?confirm=true');
    expect(root().textContent).toContain('Type delete to confirm.');
  });
  it('sends one deletion and closes after success', () => {
    submit('delete');
    submit('delete');
    const req = http.expectOne('/api/settings/storage?confirm=true');
    expect(req.request.method).toBe('DELETE');
    req.flush({ files_removed: 2, failed_files: 0 });
    expect(close).toHaveBeenCalledWith(true);
  });
  it('closes saying nothing was removed when there was nothing stored', () => {
    submit('delete');
    http.expectOne('/api/settings/storage?confirm=true').flush({ files_removed: 0, failed_files: 0 });
    expect(close).toHaveBeenCalledWith(false);
  });
  it('still says files went when it is closed after a partial failure', () => {
    submit('delete');
    http.expectOne('/api/settings/storage?confirm=true').flush({ files_removed: 2, failed_files: 1 });
    fixture.detectChanges();
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Keep statements')!.click();
    expect(close).toHaveBeenCalledWith(true);
  });
  it('keeps partial failures open for a retry', () => {
    submit('delete');
    http
      .expectOne('/api/settings/storage?confirm=true')
      .flush({ files_removed: 2, failed_files: 1 });
    fixture.detectChanges();
    expect(close).not.toHaveBeenCalled();
    expect(root().textContent).toContain('1 file could not be deleted');
    submit('delete');
    http
      .expectOne('/api/settings/storage?confirm=true')
      .flush({ files_removed: 1, failed_files: 0 });
    expect(close).toHaveBeenCalled();
  });
  it('does not claim nothing changed on a server failure', () => {
    submit('delete');
    http
      .expectOne('/api/settings/storage?confirm=true')
      .flush({}, { status: 500, statusText: 'Error' });
    fixture.detectChanges();
    expect(root().textContent).toContain('Some files may already have been deleted');
  });
});
