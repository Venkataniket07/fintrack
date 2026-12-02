export type Slot = 1 | 2 | 3 | 4 | 5 | 6;

export interface CategoryColour {
  /** Chart slot; null is "Other". */
  slot: Slot | null;
  /** The family's name, which a legend shows beside the colour. */
  family: string;
  /** A CSS value for a fill or a swatch. */
  colour: string;
}

const FAMILIES: { slot: Slot; family: string; keys: string[] }[] = [
  {
    slot: 1,
    family: 'Home and bills',
    keys: ['rent', 'bills_utilities', 'home_services', 'loan_emi', 'insurance'],
  },
  { slot: 2, family: 'Food', keys: ['groceries', 'food_dining'] },
  { slot: 3, family: 'Getting around', keys: ['transport', 'travel'] },
  {
    slot: 4,
    family: 'Shopping and leisure',
    keys: ['shopping', 'entertainment', 'personal_care', 'gifts_donations', 'apps_software'],
  },
  { slot: 5, family: 'Health and learning', keys: ['health', 'education', 'exam_fees'] },
  {
    slot: 6,
    family: 'Money and official',
    keys: [
      'government_taxes',
      'bank_charges',
      'tax_tds',
      'professional_services',
      'fund_transfers',
    ],
  },
];

const OTHER: CategoryColour = { slot: null, family: 'Other', colour: 'var(--ft-cat-other)' };

const BY_KEY = new Map<string, CategoryColour>(
  FAMILIES.flatMap(({ slot, family, keys }) =>
    keys.map((key): [string, CategoryColour] => [
      key,
      { slot, family, colour: `var(--ft-cat-${slot})` },
    ]),
  ),
);

/** Every key the table names, for the check against backend/categories.yaml. */
export const MAPPED_CATEGORY_KEYS: readonly string[] = [...BY_KEY.keys()];

/**
 * The colour of a spending category, from its stable key. It depends on the key alone, so a filter or a
 * different period never repaints a category; a key that is not in the table (one the owner added, an
 * unknown or empty key) is Other, and no hue is generated.
 */
export function categoryColour(key: string | null | undefined): CategoryColour {
  return (key ? BY_KEY.get(key) : undefined) ?? OTHER;
}
