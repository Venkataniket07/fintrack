import { whole } from './dash-money';

describe('whole', () => {
  it.each([
    [100, '₹1'],
    [150, '₹1.50'],
    [1128450, '₹11,284.50'],
    [1128400, '₹11,284'],
    [199999, '₹1,999.99'],
    [0, '₹0'],
  ])('shows %i paise as %s', (paise, text) => {
    expect(whole(paise)).toBe(text);
  });
});
