import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { AccountsService, apiReason } from './accounts.service';
import { UNREACHABLE } from './api-error';
import { Snackbar } from './shared/snackbar';
import { account } from './testing/account-fixture';

describe('AccountsService', () => {
  let http: HttpTestingController;
  let service: AccountsService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(AccountsService);
  });

  afterEach(() => http.verify());

  it('loads the accounts from the relative API url', () => {
    service.load();
    expect(service.state()).toBe('loading');
    http.expectOne('/api/accounts').flush([account(), account({ id: 2, name: 'Test Savings Two' })]);
    expect(service.state()).toBe('ready');
    expect(service.accounts().map((a) => a.id)).toEqual([1, 2]);
  });

  it('reports a failed load and recovers on retry', () => {
    service.load();
    http.expectOne('/api/accounts').flush('down', { status: 500, statusText: 'Server Error' });
    expect(service.state()).toBe('error');
    service.load();
    expect(service.state()).toBe('loading');
    http.expectOne('/api/accounts').flush([account()]);
    expect(service.state()).toBe('ready');
    expect(service.accounts().length).toBe(1);
  });

  it('lists only suggestions that are still waiting for a decision', () => {
    service.load();
    http.expectOne('/api/accounts').flush([
      account({ id: 1, holder_name: 'Test User One', holder_name_status: 'suggested' }),
      account({ id: 2, holder_name: 'Test User One', holder_name_status: 'confirmed' }),
      account({ id: 3, holder_name: 'Test User One', holder_name_status: 'rejected' }),
      account({ id: 4 }),
    ]);
    expect(service.pendingNames().map((a) => a.id)).toEqual([1]);
  });

  describe('create and edit', () => {
    const values = {
      kind: 'savings',
      name: 'Test Savings Two',
      bank: 'HDFC',
      account_no_masked: null,
      parent_account_id: null,
    } as const;

    beforeEach(() => {
      service.load();
      http.expectOne('/api/accounts').flush([account()]);
    });

    it('posts the values, adds the saved account to the list and announces it', () => {
      let saved: number | undefined;
      service.create(values).subscribe((a) => (saved = a.id));
      const req = http.expectOne('/api/accounts');
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual(values);
      req.flush(account({ id: 2, name: 'Test Savings Two' }), { status: 201, statusText: 'Created' });
      expect(saved).toBe(2);
      expect(service.accounts().map((a) => a.id)).toEqual([1, 2]);
      expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('Added Test Savings Two.');
    });

    it('patches only name, number and parent, and replaces that account', () => {
      service.update(1, { ...values, name: 'Test Renamed', account_no_masked: 'XXXX0002' }).subscribe();
      const req = http.expectOne('/api/accounts/1');
      expect(req.request.method).toBe('PATCH');
      expect(req.request.body).toEqual({ name: 'Test Renamed', account_no_masked: 'XXXX0002', parent_account_id: null });
      req.flush(account({ id: 1, name: 'Test Renamed', account_no_masked: 'XXXX0002' }));
      expect(service.accounts().map((a) => a.name)).toEqual(['Test Renamed']);
      expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('Saved Test Renamed.');
    });

    it('leaves the list and the notice alone when the save fails', () => {
      let failure = '';
      service.create(values).subscribe({ error: (e: unknown) => (failure = apiReason(e as HttpErrorResponse)) });
      http.expectOne('/api/accounts').flush({ detail: 'parent account not found' }, { status: 400, statusText: 'Bad Request' });
      expect(failure).toBe('parent account not found');
      expect(service.accounts().length).toBe(1);
      expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('');
    });

    it('gives a plain reason when the server sent none', () => {
      let failure = '';
      service.update(1, values).subscribe({ error: (e: unknown) => (failure = apiReason(e as HttpErrorResponse)) });
      http.expectOne('/api/accounts/1').flush('boom', { status: 500, statusText: 'Server Error' });
      expect(failure).toBe('Could not save that. Try again.');
    });
  });

  describe('own-name decision', () => {
    const suggested = account({ id: 1, holder_name: 'Test User One', holder_name_status: 'suggested' });

    beforeEach(() => {
      service.load();
      http.expectOne('/api/accounts').flush([suggested, account({ id: 2, name: 'Test Savings Two' })]);
    });

    it('sends nothing until a decision is made', () => {
      expect(service.pendingNames().length).toBe(1);
      http.expectNone('/api/accounts/1/own-name/confirm');
    });

    it('confirm posts once, replaces that account only, and announces it', () => {
      service.confirmOwnName(1);
      expect(service.busyId()).toBe(1);
      const req = http.expectOne('/api/accounts/1/own-name/confirm');
      expect(req.request.method).toBe('POST');
      req.flush({ ...suggested, holder_name_status: 'confirmed' });
      expect(service.busyId()).toBeNull();
      expect(service.accounts().map((a) => a.holder_name_status)).toEqual(['confirmed', null]);
      expect(service.pendingNames()).toEqual([]);
      expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('Saved “Test User One” as your own name.');
      expect(service.actionError()).toBeNull();
    });

    it('reject posts to its own url and says nothing was saved', () => {
      service.rejectOwnName(1);
      const req = http.expectOne('/api/accounts/1/own-name/reject');
      expect(req.request.method).toBe('POST');
      req.flush({ ...suggested, holder_name_status: 'rejected' });
      expect(service.accounts()[0].holder_name_status).toBe('rejected');
      expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('Not saved. “Test User One” will not be offered again.');
    });

    it('shows the server reason when the name cannot be saved, and keeps the suggestion', () => {
      service.confirmOwnName(1);
      http
        .expectOne('/api/accounts/1/own-name/confirm')
        .flush({ detail: 'name alias already belongs to another party' }, { status: 409, statusText: 'Conflict' });
      expect(service.actionError()).toEqual({ id: 1, message: 'name alias already belongs to another party' });
      expect(service.pendingNames().map((a) => a.id)).toEqual([1]);
      expect(service.busyId()).toBeNull();
      expect(TestBed.inject(Snackbar).current()?.text ?? '').toBe('');
    });

    it('falls back to a plain message when the server gives no reason', () => {
      service.rejectOwnName(1);
      http.expectOne('/api/accounts/1/own-name/reject').flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.actionError()).toEqual({ id: 1, message: 'Could not save that. Try again.' });
    });

    it('says the API could not be reached when nothing answered', () => {
      service.rejectOwnName(1);
      http.expectOne('/api/accounts/1/own-name/reject').error(new ProgressEvent('error'));
      expect(service.actionError()).toEqual({ id: 1, message: UNREACHABLE });
    });

    it('ignores a second click while one decision is in flight', () => {
      service.confirmOwnName(1);
      service.confirmOwnName(1);
      service.rejectOwnName(1);
      http.expectOne('/api/accounts/1/own-name/confirm').flush({ ...suggested, holder_name_status: 'confirmed' });
    });
  });
});
