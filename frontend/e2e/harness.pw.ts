import { expect, test, FIXED_NOW_ISO, openRoute } from './fixtures';

// Proves the harness itself: the seeded server, the saved login, the fixed clock and the logged-out path.

test('a logged-in visit to / shows the seeded November 2026 dashboard', async ({ page }) => {
  await openRoute(page, '/');

  await expect(page).toHaveTitle('Dashboard');
  await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();

  // The clock is fixed, so the default range is the whole of November 2026.
  expect(await page.evaluate(() => new Date().toISOString())).toBe(FIXED_NOW_ISO);
  // ICU names the zone Asia/Calcutta, so the offset (minutes behind UTC) is what is compared.
  expect(await page.evaluate(() => new Date().getTimezoneOffset())).toBe(-330);

  // Seeded figures (invented): November spend 7,295,370 paise and income 19,999,999 paise.
  const main = page.locator('main#main');
  await expect(main).toBeVisible();
  await expect(main).toContainText('Nov 2026');
  await expect(main).toContainText('₹72,953.70');
  await expect(main).toContainText('₹1,99,999.99');
});

test.describe('without a saved login', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('/login shows the login form', async ({ page }) => {
    await openRoute(page, '/login');

    await expect(page).toHaveTitle('Log in');
    await expect(page.getByRole('heading', { level: 1, name: 'Log in' })).toBeVisible();
    await expect(page.locator('#password')).toBeVisible();
  });
});
