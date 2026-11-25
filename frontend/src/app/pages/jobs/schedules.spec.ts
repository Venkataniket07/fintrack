import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { flat } from '../../testing/dialog-helpers';
import { schedule } from '../../testing/jobs-fixture';
import { JobSchedules } from './schedules';

describe('Schedules page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<JobSchedules>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [JobSchedules],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  const root = () => fixture.nativeElement as HTMLElement;

  function open(items = [schedule(1)]) {
    fixture = TestBed.createComponent(JobSchedules);
    fixture.detectChanges();
    http.expectOne('/api/jobs/schedules').flush({ schedules: items });
    fixture.detectChanges();
  }

  it('says what each schedule does, when it repeats and what happens after a stop of the app', () => {
    open();
    const row = flat(root().querySelector('tbody tr'));
    expect(row).toContain('Housekeeping');
    expect(row).toContain('Removes finished jobs older than 30 days');
    expect(row).toContain('Daily at 03:30');
    expect(row).toContain('Run once for the missed ones');
    expect(row).toContain('—'); // never run yet
  });

  it('words an interval in the biggest unit that divides it', () => {
    open([
      schedule(1, { kind: 'interval', daily_at: null, interval_seconds: 3600 }),
      schedule(2, { kind: 'interval', daily_at: null, interval_seconds: 7200 }),
      schedule(3, { kind: 'interval', daily_at: null, interval_seconds: 900 }),
      schedule(4, { kind: 'interval', daily_at: null, interval_seconds: 45 }),
    ]);
    const cells = [...root().querySelectorAll('tbody tr')].map((r) =>
      flat(r.querySelectorAll('td')[1]),
    );
    expect(cells).toEqual(['Every hour', 'Every 2 hours', 'Every 15 minutes', 'Every 45 seconds']);
  });

  it('switches a schedule off and shows it off', () => {
    open();
    const box = root().querySelector('input[type="checkbox"]') as HTMLInputElement;
    expect(box.checked).toBe(true);
    box.checked = false;
    box.dispatchEvent(new Event('change'));
    const r = http.expectOne('/api/jobs/schedules/1');
    expect(r.request.body).toEqual({ enabled: false });
    r.flush(schedule(1, { enabled: false }));
    fixture.detectChanges();
    expect((root().querySelector('input[type="checkbox"]') as HTMLInputElement).checked).toBe(
      false,
    );
    expect(flat(root().querySelectorAll('tbody td')[4])).toBe('—'); // a schedule that is off has no next run
  });

  it('puts the switch back and says why when the API refuses', () => {
    open();
    const box = root().querySelector('input[type="checkbox"]') as HTMLInputElement;
    box.checked = false;
    box.dispatchEvent(new Event('change'));
    http
      .expectOne('/api/jobs/schedules/1')
      .flush(
        { detail: { code: 'schedule_not_found', message: 'There is no such schedule.' } },
        { status: 404, statusText: 'Not Found' },
      );
    fixture.detectChanges();
    expect(flat(root())).toContain('There is no such schedule.');
    expect((root().querySelector('input[type="checkbox"]') as HTMLInputElement).checked).toBe(true);
  });

  it('says nothing is scheduled', () => {
    open([]);
    expect(flat(root())).toContain('Nothing is scheduled.');
  });
});
