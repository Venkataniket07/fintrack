import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Backup } from './backup';

describe('Backup page', () => {
  let fixture: ComponentFixture<Backup>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Backup],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    fixture = TestBed.createComponent(Backup);
    fixture.detectChanges();
  });

  afterEach(() => TestBed.inject(HttpTestingController).verify());

  const root = () => fixture.nativeElement as HTMLElement;
  const link = (label: string) =>
    [...root().querySelectorAll('a')].find((a) => a.textContent?.trim() === label);

  it('has a heading and says nothing here changes the data', () => {
    expect(root().querySelector('h1')?.textContent).toContain('Backup');
    expect(root().textContent).toContain('Nothing on this page changes your data');
  });

  it.each([
    ['Download the backup (zip)', '/api/backup/zip'],
    ['Download the transactions (CSV)', '/api/backup/transactions.csv'],
    ['Download the export (JSON)', '/api/backup/export.json'],
  ])('offers "%s" as a download link to %s', (label, href) => {
    const a = link(label);
    expect(a).toBeDefined();
    expect(a!.getAttribute('href')).toBe(href);
    expect(a!.hasAttribute('download')).toBe(true);
  });

  it('makes no request on its own: the downloads are plain links', () => {
    // verify() in afterEach fails on any request the page made.
    expect(root().querySelectorAll('a[download]').length).toBe(3);
  });

  it('says what each file holds and what it leaves out', () => {
    const text = root().textContent?.replace(/\s+/g, ' ') ?? '';
    expect(text).toContain('every stored statement file');
    expect(text).toContain('Confirmed and suggested transfers are marked, not removed');
    expect(text).toContain('no password hash and no statement files');
  });

  it('says how the data is loaded back, with the command', () => {
    const text = root().textContent?.replace(/\s+/g, ' ') ?? '';
    expect(text).toContain('python -m app.tools.load_export');
    expect(text).toContain('refuses a database that already has data');
  });
});
