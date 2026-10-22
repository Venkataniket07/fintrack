import { InrPipe, formatInr } from './inr';

// Back to integer paise from the formatted text, to prove nothing is lost on the way out.
function toPaise(text: string): number {
  const negative = text.startsWith('−');
  const [rupees, cents = '00'] = text.replace(/[^\d.]/g, '').split('.');
  return (negative ? -1 : 1) * (Number(rupees) * 100 + Number(cents));
}

describe('formatInr', () => {
  it('uses Indian grouping and always two decimals', () => {
    expect(formatInr(33535000)).toBe('₹3,35,350.00');
    expect(formatInr(5)).toBe('₹0.05');
    expect(formatInr(0)).toBe('₹0.00');
    expect(formatInr(12345678900)).toBe('₹12,34,56,789.00');
  });

  it('shows debits with a real minus sign and credits with a plus only when signed', () => {
    expect(formatInr(-1800000)).toBe('−₹18,000.00');
    expect(formatInr(8500000)).toBe('₹85,000.00');
    expect(formatInr(8500000, { signed: true })).toBe('+₹85,000.00');
    expect(formatInr(0, { signed: true })).toBe('₹0.00');
  });

  it('drops .00 only when asked, and never hides paise', () => {
    expect(formatInr(45865100, { whole: true })).toBe('₹4,58,651');
    expect(formatInr(45865105, { whole: true })).toBe('₹4,58,651.05');
  });

  it('round-trips integer paise', () => {
    for (const paise of [0, 1, 99, 100, 101, 33535000, -1800000, -5, 9007199254740991]) {
      expect(toPaise(formatInr(paise))).toBe(paise);
    }
  });

  it('is visible about missing or non-integer values', () => {
    expect(formatInr(null)).toBe('—');
    expect(formatInr(undefined)).toBe('—');
    expect(formatInr(10.5)).toBe('Invalid amount');
    expect(formatInr(Number.NaN)).toBe('Invalid amount');
  });
});

describe('InrPipe', () => {
  it('formats through the same function', () => {
    expect(new InrPipe().transform(33535000)).toBe('₹3,35,350.00');
    expect(new InrPipe().transform(100, { signed: true })).toBe('+₹1.00');
  });
});
