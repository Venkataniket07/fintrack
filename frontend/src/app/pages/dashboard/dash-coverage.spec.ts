import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Account } from '../../models/account';
import { AccountCover, ReportSummary } from '../../models/report';
import { account } from '../../testing/account-fixture';
import { flat } from '../../testing/dialog-helpers';
import { summary } from '../../testing/report-fixture';
import { DashCoverage } from './dash-coverage';

const cover = (id: number, name: string, last: string | null, missing: [string, string][] = []): AccountCover => ({
  account_id: id,
  account_name: name,
  last_covered: last,
  missing: missing.map(([date_from, date_to]) => ({ date_from, date_to })),
});

describe('DashCoverage (which days have a statement)', () => {
  let fixture: ComponentFixture<DashCoverage>;

  function show(coverage: AccountCover[], accounts: Account[] = [], over: Partial<ReportSummary> = {}) {
    fixture = TestBed.createComponent(DashCoverage);
    fixture.componentRef.setInput('summary', summary({ date_from: '2026-10-01', date_to: '2026-10-26', coverage, ...over }));
    fixture.componentRef.setInput('accounts', accounts);
    fixture.componentRef.setInput('rangeLabel', 'Oct 2026');
    fixture.detectChanges();
  }

  const root = () => fixture.nativeElement as HTMLElement;
  const rows = () => [...root().querySelectorAll('.cov-row')];
  const finding = () => flat(root().querySelector('.finding'));

  it('is named for what it shows, with the range beside it', () => {
    show([cover(1, 'Test Savings', '2026-10-26')]);
    expect(flat(root().querySelector('h2'))).toBe('Statements imported');
    expect(flat(root().querySelector('.meta'))).toBe('Oct 2026');
  });

  it('has a row for each account with its bank and last four digits, a bar and the days covered', () => {
    show([cover(1, 'Test Savings', '2026-10-26')], [account({ id: 1, bank: 'HDFC', account_no_masked: 'XXXX0001' })]);
    expect(rows().length).toBe(1);
    expect(flat(rows()[0].querySelector('.nm'))).toBe('Test SavingsHDFC ••0001');
    expect(flat(rows()[0].querySelector('.pc'))).toBe('26 of 26 days');
    expect(rows()[0].querySelector('.track')?.getAttribute('aria-label')).toBe('Test Savings: statements for 26 of 26 days');
    expect(rows()[0].querySelectorAll('.track i').length).toBe(1);
  });

  it('leaves the missing days out of the bar and names them under it', () => {
    show([
      cover(1, 'Test Savings', '2026-10-26'),
      cover(2, 'Test Current', '2026-10-19', [['2026-10-20', '2026-10-26']]),
    ]);
    expect(flat(rows()[1].querySelector('.pc'))).toBe('19 of 26 days');
    const bar = rows()[1].querySelector<HTMLElement>('.track i')!;
    expect(bar.style.left).toBe('0%');
    expect(bar.style.width).toBe('73.08%');
    expect(finding()).toBe('No statement: Test Current 20–26 Oct. Spends and income on those days are missing from the totals.');
  });

  it('draws a bar in two parts around a hole in the middle', () => {
    show([cover(1, 'Test Savings', '2026-10-26', [['2026-10-10', '2026-10-10']])]);
    expect(rows()[0].querySelectorAll('.track i').length).toBe(2);
    expect(finding()).toContain('Test Savings 10 Oct.');
  });

  it('draws no bar for an account with no statement at all', () => {
    show([cover(1, 'Test Savings', null, [['2026-10-01', '2026-10-26']])]);
    expect(flat(rows()[0].querySelector('.pc'))).toBe('0 of 26 days');
    expect(rows()[0].querySelectorAll('.track i').length).toBe(0);
    expect(finding()).toContain('Test Savings 1–26 Oct');
  });

  it('names two gaps and counts the rest', () => {
    show([
      cover(1, 'Test Savings', '2026-10-26', [
        ['2026-10-02', '2026-10-02'],
        ['2026-10-05', '2026-10-06'],
        ['2026-10-09', '2026-10-09'],
      ]),
    ]);
    expect(finding()).toContain('Test Savings 2 Oct, 5–6 Oct and 1 more.');
  });

  it('says every account has a statement for every day when nothing is missing', () => {
    show([cover(1, 'Test Savings', '2026-10-26'), cover(2, 'Test Current', '2026-10-26')]);
    expect(finding()).toBe('Every account has a statement for every day of this range.');
  });

  it('explains the two kinds of bar', () => {
    show([cover(1, 'Test Savings', '2026-10-26')]);
    expect(flat(root().querySelector('.cov-key'))).toBe('Statement imported No statement');
  });

  it('says there is no account to show when there is none', () => {
    show([]);
    expect(rows().length).toBe(0);
    expect(flat(root())).toContain('No account has a statement to count.');
  });

  it('shows complete coverage as a success, not as a warning', () => {
    show([cover(1, 'Test Savings', '2026-10-26')]);
    const ok = root().querySelector('.finding')!;
    expect(ok.classList.contains('ok')).toBe(true);
    expect(ok.querySelector('.tick')).not.toBeNull();
    expect(ok.querySelector('.warn')).toBeNull();
  });

  describe('the one line a folded card shows', () => {
    const head = () => flat(root().querySelector('.disc span'));

    it('counts the complete accounts and those with gaps', () => {
      show([
        cover(1, 'Test Savings', '2026-10-26'),
        cover(2, 'Test Current', '2026-10-19', [['2026-10-20', '2026-10-26']]),
        cover(3, 'Test Card', null, [['2026-10-01', '2026-10-26']]),
      ]);
      expect(head()).toBe('1 of 3 accounts complete · 2 with gaps');
    });

    it('says all are complete when none has a gap', () => {
      show([cover(1, 'Test Savings', '2026-10-26')]);
      expect(head()).toBe('All 1 account complete');
    });

    it('is closed until it is pressed', () => {
      show([cover(1, 'Test Savings', '2026-10-26')]);
      const disc = root().querySelector<HTMLButtonElement>('.disc')!;
      expect(disc.getAttribute('aria-expanded')).toBe('false');
      expect(root().querySelector('.body')?.classList.contains('shut')).toBe(true);
      disc.click();
      fixture.detectChanges();
      expect(disc.getAttribute('aria-expanded')).toBe('true');
      expect(root().querySelector('.body')?.classList.contains('shut')).toBe(false);
    });
  });
});
