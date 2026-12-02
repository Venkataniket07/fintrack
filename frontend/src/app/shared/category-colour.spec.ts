import { readFileSync } from 'node:fs';
import { MAPPED_CATEGORY_KEYS, categoryColour } from './category-colour';

// [key, kind] for every entry in the shipped rules file.
function shippedCategories(): [string, string][] {
  const text = readFileSync(`${process.cwd()}/../backend/categories.yaml`, 'utf8');
  const found: [string, string][] = [];
  let key = '';
  for (const line of text.split('\n')) {
    const k = line.match(/^\s*- key:\s*([a-z_]+)/);
    if (k) key = k[1];
    const kind = line.match(/^\s+kind:\s*(\w+)/);
    if (kind && key) {
      found.push([key, kind[1]]);
      key = '';
    }
  }
  return found;
}

describe('categoryColour', () => {
  it('gives a category the same slot every time', () => {
    expect(categoryColour('groceries')).toEqual(categoryColour('groceries'));
    expect(categoryColour('groceries').slot).toBe(2);
  });

  it('puts the categories of one family on one colour', () => {
    expect(categoryColour('rent').colour).toBe(categoryColour('insurance').colour);
    expect(categoryColour('rent').colour).toBe('var(--ft-cat-1)');
    expect(categoryColour('rent').family).toBe('Home and bills');
  });

  it.each([null, undefined, '', 'owner_added', 'income_salary'])('shows %j as Other', (key) => {
    expect(categoryColour(key)).toEqual({
      slot: null,
      family: 'Other',
      colour: 'var(--ft-cat-other)',
    });
  });

  it('names each key in one family only', () => {
    expect(new Set(MAPPED_CATEGORY_KEYS).size).toBe(MAPPED_CATEGORY_KEYS.length);
  });

  describe('against backend/categories.yaml', () => {
    const shipped = shippedCategories();

    it('reads the shipped categories', () => {
      expect(shipped.length).toBeGreaterThan(20);
    });

    it('names only keys that exist, so a rename shows up here', () => {
      const keys = shipped.map(([key]) => key);
      expect(MAPPED_CATEGORY_KEYS.filter((key) => !keys.includes(key))).toEqual([]);
    });

    it('has a family for every shipped expense category', () => {
      const missing = shipped
        .filter(([key, kind]) => kind === 'expense' && !MAPPED_CATEGORY_KEYS.includes(key))
        .map(([key]) => key);
      expect(missing, 'an expense key with no family shows as Other').toEqual([]);
    });
  });
});
