import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ReportService } from './report.service';
import { summary } from './testing/report-fixture';

describe('ReportService', () => {
  let http: HttpTestingController;
  let service: ReportService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    service = TestBed.inject(ReportService);
  });

  afterEach(() => http.verify());

  const call = () => http.expectOne((r) => r.url === '/api/reports/summary');

  it('asks for the period by both dates and keeps the answer', () => {
    service.load('2026-10-01', '2026-10-26');
    expect(service.state()).toBe('loading');
    const req = call();
    expect(req.request.method).toBe('GET');
    expect(req.request.params.get('date_from')).toBe('2026-10-01');
    expect(req.request.params.get('date_to')).toBe('2026-10-26');
    req.flush(summary());
    expect(service.state()).toBe('ready');
    expect(service.summary()?.income.total_paise).toBe(9100000);
  });

  it('narrows the summary, the period before and the months to one account, and sends none for all', () => {
    service.load('2026-10-01', '2026-10-26', false, 2);
    expect(call().request.params.get('account_id')).toBe('2');
    service.loadPrevious('2026-09-01', '2026-09-26', 2);
    expect(call().request.params.get('account_id')).toBe('2');
    service.loadMonths({ from: '2026-10-01', to: '2026-10-26' }, null, false, 2);
    expect(http.expectOne((r) => r.url === '/api/reports/monthly').request.params.get('account_id')).toBe('2');
    service.load('2026-10-01', '2026-10-26');
    expect(call().request.params.has('account_id')).toBe(false);
  });

  it('keeps the totals on screen during a quiet reload, replaces them with the new answer, and keeps them if it fails', () => {
    service.load('2026-10-01', '2026-10-26');
    call().flush(summary());
    service.load('2026-10-01', '2026-10-26', true);
    expect(service.state()).toBe('ready');
    expect(service.summary()).not.toBeNull();
    call().flush(summary({ has_imports: false }));
    expect(service.summary()?.has_imports).toBe(false);
    service.load('2026-10-01', '2026-10-26', true);
    call().flush('down', { status: 500, statusText: 'Server Error' });
    expect(service.state()).toBe('ready');
    expect(service.summary()?.has_imports).toBe(false);
  });

  describe('what the figures on screen were read for', () => {
    it('keeps when and for what the last good read was, and says no refresh has failed', () => {
      service.load('2026-10-01', '2026-10-26', false, 2);
      call().flush(summary());
      expect(service.loaded()).toMatchObject({ from: '2026-10-01', to: '2026-10-26', account: 2 });
      expect(service.loaded()?.at).toMatch(/^\d\d:\d\d$/);
      expect(service.refreshFailed()).toBe(false);
    });

    it('flags a failed quiet reload, keeps the figures and when they were read, and clears it on the next good read', () => {
      service.load('2026-10-01', '2026-10-26');
      call().flush(summary());
      const at = service.loaded()?.at;
      service.load('2026-10-01', '2026-10-26', true);
      call().flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.refreshFailed()).toBe(true);
      expect(service.summary()).not.toBeNull();
      expect(service.state()).toBe('ready');
      expect(service.loaded()?.at).toBe(at);
      service.load('2026-10-01', '2026-10-26', true);
      call().flush(summary());
      expect(service.refreshFailed()).toBe(false);
    });

    it('holds no figures and no claim about earlier ones when a read for a new range fails', () => {
      service.load('2026-10-01', '2026-10-26');
      call().flush(summary());
      service.load('2026-09-01', '2026-09-30');
      call().flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.state()).toBe('error');
      expect(service.summary()).toBeNull();
      expect(service.loaded()).toBeNull();
      expect(service.refreshFailed()).toBe(false);
    });

    it('does not flag a quiet failure when there was nothing on screen to keep', () => {
      service.load('2026-10-01', '2026-10-26', true);
      call().flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.refreshFailed()).toBe(false);
    });
  });

  it('a newer period cancels an older one still in flight', () => {
    service.load('2026-09-01', '2026-09-30');
    const slow = call();
    service.load('2026-10-01', '2026-10-26');
    expect(slow.cancelled).toBe(true);
    call().flush(summary({ date_from: '2026-10-01' }));
    expect(service.summary()?.date_from).toBe('2026-10-01');
  });

  it("keeps the API's own words when it refuses the period, and drops the old totals", () => {
    service.load('2026-10-01', '2026-10-26');
    call().flush(summary());
    service.load('2024-01-01', '2026-10-26');
    call().flush(
      { detail: { code: 'range_too_long', message: 'Choose up to one year.' } },
      { status: 400, statusText: 'Bad Request' },
    );
    expect(service.state()).toBe('ready');
    expect(service.refusal()).toBe('Choose up to one year.');
    expect(service.summary()).toBeNull();
  });

  it('reports a failure to reach the API, and recovers on the next load', () => {
    service.load('2026-10-01', '2026-10-26');
    call().flush('down', { status: 500, statusText: 'Server Error' });
    expect(service.state()).toBe('error');
    expect(service.refusal()).toBe('');
    service.load('2026-10-01', '2026-10-26');
    call().flush(summary());
    expect(service.state()).toBe('ready');
  });

  it('clears an earlier refusal when a new load starts', () => {
    service.load('2024-01-01', '2026-10-26');
    call().flush({ detail: { code: 'bad_range', message: 'x' } }, { status: 400, statusText: 'Bad Request' });
    service.load('2026-10-01', '2026-10-26');
    expect(service.refusal()).toBe('');
    call().flush(summary());
  });

  describe('the period before', () => {
    it('asks for the earlier period by both dates and keeps the answer apart from the totals', () => {
      service.load('2026-10-01', '2026-10-26');
      call().flush(summary());
      service.loadPrevious('2026-09-01', '2026-09-26');
      const req = call();
      expect(req.request.params.get('date_from')).toBe('2026-09-01');
      expect(req.request.params.get('date_to')).toBe('2026-09-26');
      req.flush(summary({ date_from: '2026-09-01' }));
      expect(service.previous()?.date_from).toBe('2026-09-01');
      expect(service.summary()?.date_from).toBe('2026-10-01');
      expect(service.state()).toBe('ready');
    });

    it('leaves no earlier totals, and the page as it is, when it cannot be read', () => {
      service.load('2026-10-01', '2026-10-26');
      call().flush(summary());
      service.loadPrevious('2026-09-01', '2026-09-26');
      call().flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.previous()).toBeNull();
      expect(service.state()).toBe('ready');
    });

    it('drops the old earlier totals while a new one loads, and a newer ask cancels an older one', () => {
      service.loadPrevious('2026-08-01', '2026-08-31');
      call().flush(summary({ date_from: '2026-08-01' }));
      service.loadPrevious('2026-09-01', '2026-09-30');
      expect(service.previous()).toBeNull();
      const slow = call();
      service.loadPrevious('2026-10-01', '2026-10-31');
      expect(slow.cancelled).toBe(true);
      call().flush(summary({ date_from: '2026-10-01' }));
      expect(service.previous()?.date_from).toBe('2026-10-01');
    });
  });

  describe('the state of the period before', () => {
    it('is loading, then ready, and error when it cannot be read, so the page can say the comparison is missing', () => {
      service.loadPrevious('2026-09-01', '2026-09-26');
      expect(service.previousState()).toBe('loading');
      call().flush(summary());
      expect(service.previousState()).toBe('ready');
      service.loadPrevious('2026-08-01', '2026-08-26');
      call().flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.previousState()).toBe('error');
    });
  });

  describe('the months', () => {
    const monthsCall = () => http.match((r) => r.url === '/api/reports/monthly');
    const month = (m: string, spend = 0) => ({
      month: m,
      date_from: `${m}-01`,
      date_to: `${m}-28`,
      spend_paise: spend,
      spend_count: spend ? 1 : 0,
      income_paise: 0,
      income_count: 0,
      invested_paise: 0,
      invested_count: 0,
      accounts: [],
      days: 28,
      covered_days: spend ? 28 : 0,
      coverage: spend ? ('full' as const) : ('none' as const),
    });

    it('asks for the range, and the months before it as a second ask when there are any, and keeps both', () => {
      service.loadMonths({ from: '2026-11-01', to: '2026-11-04' }, { from: '2026-06-01', to: '2026-10-31' });
      expect(service.monthsState()).toBe('loading');
      const [within, before] = monthsCall();
      expect(within.request.params.get('date_from')).toBe('2026-11-01');
      expect(within.request.params.get('date_to')).toBe('2026-11-04');
      expect(before.request.params.get('date_from')).toBe('2026-06-01');
      expect(before.request.params.get('date_to')).toBe('2026-10-31');
      within.flush({ months: [month('2026-11', 500)] });
      expect(service.monthsState()).toBe('loading');
      before.flush({ months: [month('2026-10', 900)] });
      expect(service.monthsState()).toBe('ready');
      expect(service.months()?.within.map((m) => m.month)).toEqual(['2026-11']);
      expect(service.months()?.before.map((m) => m.month)).toEqual(['2026-10']);
    });

    it('makes one ask when the range has six months of its own', () => {
      service.loadMonths({ from: '2026-01-01', to: '2026-08-15' }, null);
      const calls = monthsCall();
      expect(calls.length).toBe(1);
      calls[0].flush({ months: [month('2026-01')] });
      expect(service.months()?.before).toEqual([]);
    });

    it('says it could not load, and holds no months, when either ask fails', () => {
      service.loadMonths({ from: '2026-11-01', to: '2026-11-04' }, { from: '2026-06-01', to: '2026-10-31' });
      const [within, before] = monthsCall();
      within.flush({ months: [month('2026-11')] });
      before.flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.monthsState()).toBe('error');
      expect(service.months()).toBeNull();
    });

    it('keeps the months on screen during a quiet reload, and keeps them if it fails', () => {
      service.loadMonths({ from: '2026-01-01', to: '2026-08-15' }, null);
      monthsCall()[0].flush({ months: [month('2026-01', 5)] });
      service.loadMonths({ from: '2026-01-01', to: '2026-08-15' }, null, true);
      expect(service.monthsState()).toBe('ready');
      expect(service.months()).not.toBeNull();
      monthsCall()[0].flush({ months: [month('2026-01', 9)] });
      expect(service.months()?.within[0].spend_paise).toBe(9);
      service.loadMonths({ from: '2026-01-01', to: '2026-08-15' }, null, true);
      monthsCall()[0].flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.monthsState()).toBe('ready');
      expect(service.months()?.within[0].spend_paise).toBe(9);
    });

    it('flags a failed quiet reload of the months and keeps them', () => {
      service.loadMonths({ from: '2026-11-01', to: '2026-11-04' }, null);
      monthsCall()[0].flush({ months: [month('2026-11', 500)] });
      service.loadMonths({ from: '2026-11-01', to: '2026-11-04' }, null, true);
      monthsCall()[0].flush('down', { status: 500, statusText: 'Server Error' });
      expect(service.monthsRefreshFailed()).toBe(true);
      expect(service.months()?.within).toHaveLength(1);
      expect(service.monthsState()).toBe('ready');
    });

    it('a newer ask cancels an older one still in flight', () => {
      service.loadMonths({ from: '2026-01-01', to: '2026-08-15' }, null);
      const [slow] = monthsCall();
      service.loadMonths({ from: '2026-02-01', to: '2026-08-15' }, null);
      expect(slow.cancelled).toBe(true);
      monthsCall()[0].flush({ months: [month('2026-02')] });
      expect(service.months()?.within[0].month).toBe('2026-02');
    });
  });
});
