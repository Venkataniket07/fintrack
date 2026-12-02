import type { Page } from '@playwright/test';
import { expect, openRoute, test } from './fixtures';

// Screenshots of the money-heavy screens at phone and desktop width against the seeded server.
// Comparison limits are in the `visual` project of playwright.config.ts. Baselines are made on CI
// only (font rendering must match); locally the project is absent unless FINTRACK_E2E_VISUAL=1.
//
// Nothing is masked: the browser clock (fixtures.ts) and the scratch server's clock (frozen_clock.py)
// are fixed, so dates and Recurring states are the same on every run and money stays in the picture.

const WIDTHS = [390, 1440] as const;
const HEIGHT = 900;

const SCREENS: readonly {
  name: string;
  path: string;
  prepare?: (page: Page) => Promise<void>;
}[] = [
  { name: 'dashboard', path: '/dashboard' },
  { name: 'transactions', path: '/transactions' },
  { name: 'rules', path: '/rules' },
  { name: 'accounts', path: '/accounts' },
  { name: 'recurring', path: '/recurring' },
  {
    name: 'import-dialog',
    path: '/imports/history',
    prepare: async (page) => {
      await page.getByRole('button', { name: 'Import statements', exact: true }).click();
      const dialog = page.locator('app-import-dialog');
      await expect(dialog.locator('#import-files')).toBeVisible();
      // The account list loads after the dialog opens; it must be in before the picture.
      await expect(dialog.locator('#import-account option')).not.toHaveCount(1);
    },
  },
];

for (const width of WIDTHS) {
  for (const screen of SCREENS) {
    test(`${screen.name} @${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: HEIGHT });
      await openRoute(page, screen.path);
      await screen.prepare?.(page);
      // Text metrics, and so every line break, depend on the web font being in place.
      await page.evaluate(() => document.fonts.ready);
      await expect(page).toHaveScreenshot(`${screen.name}-${width}.png`);
    });
  }
}
