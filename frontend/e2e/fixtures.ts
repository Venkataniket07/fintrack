import { expect, test as base, type Page } from '@playwright/test';

export { expect };

// The data ends on 2026-11-30, so the Dashboard's "this month so far" is all of November 2026.
// 10:00 at +05:30 is 04:30 UTC.
export const FIXED_NOW_ISO = '2026-11-30T04:30:00.000Z';

function required(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`${name} is not set: the specs must run through global-setup`);
  return value;
}

/** Absolute address of a path on the scratch server. */
export function appUrl(path = '/'): string {
  return new URL(path, required('FINTRACK_E2E_BASE_URL')).toString();
}

/**
 * Specs import `test` from here. Compared with Playwright's: the address and the saved login come
 * from global-setup (a spec can still override `storageState`), and every page has `Date` fixed.
 */
export const test = base.extend({
  baseURL: async ({}, use) => {
    await use(required('FINTRACK_E2E_BASE_URL'));
  },
  storageState: async ({ storageState }, use) => {
    await use(storageState ?? required('FINTRACK_E2E_STORAGE_STATE'));
  },
  // Fixed rather than installed: timers keep running, so the app's waits and animations still finish.
  context: async ({ context }, use) => {
    await context.clock.setFixedTime(new Date(FIXED_NOW_ISO));
    await use(context);
  },
});

/** Opens a route and waits until the network is quiet and no loading placeholder is left. */
export async function openRoute(page: Page, path: string): Promise<void> {
  await page.goto(appUrl(path));
  await page.waitForLoadState('networkidle');
  await expect(page.locator('.skeleton')).toHaveCount(0);
  await expect(page.getByRole('status').filter({ hasText: /^Loading/ })).toHaveCount(0);
}
