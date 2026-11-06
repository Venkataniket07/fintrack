import { closeness } from './name-closeness';

describe('closeness of two names the API calls close', () => {
  it('says the same words in another order', () => {
    expect(closeness('Kumar Ravi', 'Ravi Kumar')).toBe('the same words in another order.');
  });

  it('ignores case, dots, dashes and titles when comparing words', () => {
    expect(closeness('KUMAR, ravi', 'Ravi-Kumar')).toBe('the same words in another order.');
    expect(closeness('Mr Ravi Kumar', 'Kumar Ravi')).toBe('the same words in another order.');
  });

  it('says an initial stands for a whole word', () => {
    expect(closeness('R Kumar', 'Ravi Kumar')).toBe(
      'one name has an initial where the other has the whole word.',
    );
    expect(closeness('Ravi Kumar', 'Kumar R.')).toBe(
      'one name has an initial where the other has the whole word.',
    );
  });

  it('does not take two sets of initials for a fit', () => {
    expect(closeness('R K', 'A B')).toBeNull();
  });

  it('says the names differ by one letter', () => {
    expect(closeness('Ravina Sharma', 'Ravina Sharmaa')).toBe('the names differ by one letter.');
    expect(closeness('Ravina Sharma', 'Ravina Sharam')).toBe('the names differ by one letter.');
  });

  it('says nothing specific for names that do not fit any of the three', () => {
    expect(closeness('Asha Rao', 'Meena Iyer')).toBeNull();
  });
});
