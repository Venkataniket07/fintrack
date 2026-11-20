import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { HistoryService } from './history.service';
import { WaitingService } from './waiting.service';
import { coverage, item, undoPreview, undoResult } from './testing/history-fixture';

describe('HistoryService', () => {
  let http: HttpTestingController;
  let service: HistoryService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(HistoryService);
  });

  afterEach(() => http.verify());

  function answer(items = [item()], cover = [coverage()]) {
    http.expectOne('/api/imports').flush(items);
    http.expectOne('/api/imports/coverage').flush(cover);
  }

  it('loads the history and the coverage together', () => {
    service.load();
    expect(service.state()).toBe('loading');
    answer([item({ id: 2 }), item({ id: 1 })]);
    expect(service.state()).toBe('ready');
    expect(service.items().map((i) => i.id)).toEqual([2, 1]);
    expect(service.coverage().length).toBe(1);
  });

  it('reports a failure of either request, and recovers on retry', () => {
    service.load();
    http.expectOne('/api/imports').flush('down', { status: 500, statusText: 'Server Error' });
    http.match('/api/imports/coverage');
    expect(service.state()).toBe('error');
    service.load();
    answer();
    expect(service.state()).toBe('ready');
  });

  it('refreshes quietly: the old list stays on screen until the new one arrives', () => {
    service.load();
    answer([item({ id: 1 })]);
    service.load(true);
    expect(service.state()).toBe('ready');
    expect(service.items().length).toBe(1);
    answer([item({ id: 1, status: 'undone' })]);
    expect(service.items()[0].status).toBe('undone');
  });

  it('deletes the stored file only with confirm=true', () => {
    let marked = 0;
    service.deleteFile(4).subscribe((r) => (marked = r.imports_marked));
    const req = http.expectOne('/api/imports/4/file?confirm=true');
    expect(req.request.method).toBe('DELETE');
    req.flush({ imports_marked: 2, file_removed: true });
    expect(marked).toBe(2);
  });

  it('undoes without unlinking unless told', () => {
    service.undo(4, false).subscribe();
    const req = http.expectOne('/api/imports/4/undo');
    expect(req.request.method).toBe('POST');
    expect(req.request.params.has('unlink_transfers')).toBe(false);
    req.flush(undoResult());
  });

  it('undoes and unlinks confirmed transfers when told', () => {
    service.undo(4, true).subscribe();
    const req = http.expectOne((r) => r.url === '/api/imports/4/undo');
    expect(req.request.params.get('unlink_transfers')).toBe('true');
    req.flush(undoResult({ confirmed_links_removed: 2 }));
  });

  it('asks the sidebar to count again after an undo, because the matcher and the series run again', () => {
    TestBed.inject(WaitingService).start();
    service.undo(4, false).subscribe();
    http.expectOne('/api/imports/4/undo').flush(undoResult());
    http.expectOne('/api/waiting').flush({ recurring: 1, transfers: 2, people: 3 });
    expect(TestBed.inject(WaitingService).counts()).toEqual({ recurring: 1, transfers: 2, people: 3 });
  });

  it('does not ask the sidebar when the undo is refused', () => {
    TestBed.inject(WaitingService).start();
    service.undo(4, false).subscribe({ error: () => undefined });
    http.expectOne('/api/imports/4/undo').flush({ detail: { code: 'confirmed_links', message: 'x' } }, { status: 409, statusText: 'Conflict' });
  });

  it('asks what an undo would drop of the user own choices', () => {
    let rows = -1;
    service.undoPreview(4).subscribe((p) => (rows = p.rows_edited));
    const req = http.expectOne('/api/imports/4/undo-preview');
    expect(req.request.method).toBe('GET');
    req.flush(undoPreview({ rows_edited: 3 }));
    expect(rows).toBe(3);
  });

  it('sends the extra confirm only when told', () => {
    service.undo(4, false, true).subscribe();
    const req = http.expectOne((r) => r.url === '/api/imports/4/undo');
    expect(req.request.params.get('confirm_edits')).toBe('true');
    req.flush(undoResult());
  });

  it('links to the stored file by import id', () => {
    expect(service.fileUrl(7)).toBe('/api/imports/7/file');
  });
});
