import { ComponentFixture, TestBed } from '@angular/core/testing';
import { TotalsChart } from './totals-chart';

describe('TotalsChart', () => {
  let fixture: ComponentFixture<TotalsChart>;

  function draw(income: number, invested: number, expense: number) {
    fixture = TestBed.createComponent(TotalsChart);
    fixture.componentRef.setInput('income', income);
    fixture.componentRef.setInput('invested', invested);
    fixture.componentRef.setInput('expense', expense);
    fixture.detectChanges();
  }

  const svg = () => (fixture.nativeElement as HTMLElement).querySelector('svg')!;
  const paths = () => [...svg().querySelectorAll('path')].map((p) => p.getAttribute('d')!);
  // The length of a bar: the path's first horizontal run plus the 4 px rounded end.
  const length = (d: string) => Number(/^M\d+ \d+h(-?\d+)/.exec(d)![1]) + 4;

  it('labels every bar with its name and exact amount', () => {
    draw(9100000, 2000000, 500000);
    const text = svg().textContent!;
    for (const part of ['Income', 'Invested', 'Expense', '₹91,000.00', '₹20,000.00', '₹5,000.00']) {
      expect(text).toContain(part);
    }
  });

  it('draws the biggest total full length and the others in proportion', () => {
    draw(1000000, 500000, 250000);
    const [income, invested, expense] = paths().map(length);
    expect(income).toBe(220); // 420 less the name column and the room for the amount
    expect(invested).toBe(110);
    expect(expense).toBe(55);
  });

  it('is an image with a title and a description a screen reader can read', () => {
    draw(100, 200, 300);
    expect(svg().getAttribute('role')).toBe('img');
    expect(svg().querySelector('title')?.textContent).toContain('Income, investment and expense');
    expect(svg().querySelector('desc')?.textContent).toBe('Income ₹1.00; Invested ₹2.00; Expense ₹3.00');
  });

  it('draws no bar for a zero total, and still shows its amount', () => {
    draw(0, 0, 500000);
    expect(paths().length).toBe(1);
    expect(svg().textContent).toContain('₹0.00');
  });

  it('draws no bars when every total is zero', () => {
    draw(0, 0, 0);
    expect(paths().length).toBe(0);
    expect(svg().textContent).toContain('Income');
  });
});
