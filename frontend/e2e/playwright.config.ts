import { existsSync } from 'node:fs';
import { isAbsolute, join, resolve } from 'node:path';
import { defineConfig } from '@playwright/test';

const frontend = resolve(__dirname, '..');
const ci = !!process.env['CI'];
// A local determinism run writes its images to a scratch folder instead of the repository.
const snapshotDir = process.env['FINTRACK_E2E_SNAPSHOT_DIR'] || undefined;
if (snapshotDir && !isAbsolute(snapshotDir))
  throw new Error(`FINTRACK_E2E_SNAPSHOT_DIR must be an absolute path, got "${snapshotDir}"`);
const snapshots = snapshotDir ?? join(__dirname, '__screenshots__');

// Baselines are made on CI only (the font rendering must match); locally the project is absent
// unless asked for, and then only when baselines exist or are being written.
const visualWanted = ci || process.env['FINTRACK_E2E_VISUAL'] === '1';
const visualReady =
  existsSync(join(snapshots, 'visual')) || process.env['FINTRACK_E2E_UPDATE'] === '1';

// Same variable as the CDP smoke test; otherwise a Playwright channel; otherwise the bundled Chromium.
const executablePath = process.env['FINTRACK_E2E_BROWSER'] || undefined;
const channel = executablePath ? undefined : process.env['FINTRACK_E2E_CHANNEL'] || undefined;

export default defineConfig({
  // The config lives in e2e/, so '.' is the e2e folder.
  testDir: '.',
  testMatch: '*.pw.ts',
  outputDir: join(frontend, 'test-results'),
  snapshotPathTemplate: `${snapshotDir ? snapshotDir.replace(/\\/g, '/') : '{testDir}/__screenshots__'}/{projectName}/{testFileName}/{arg}{ext}`,
  globalSetup: './global-setup.ts',
  fullyParallel: false,
  workers: 1,
  forbidOnly: ci,
  // A retry that passes hides a flake; the smoke and known-defect projects must pass first time.
  retries: ci ? 1 : 0,
  timeout: 30_000,
  expect: { timeout: 10_000 },
  reporter: [
    ['list'],
    ['html', { outputFolder: join(frontend, 'playwright-report'), open: 'never' }],
  ],
  use: {
    browserName: 'chromium',
    colorScheme: 'dark',
    reducedMotion: 'reduce',
    locale: 'en-IN',
    timezoneId: 'Asia/Kolkata',
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    trace: 'on-first-retry',
    launchOptions: { executablePath, channel },
  },
  projects: [
    { name: 'harness', testMatch: 'harness.pw.ts' },
    { name: 'layout', testMatch: 'layout.pw.ts' },
    { name: 'known-defects', testMatch: 'known-defects.pw.ts', retries: 0 },
    { name: 'a11y', testMatch: 'a11y.pw.ts' },
    { name: 'smoke', testMatch: 'smoke.pw.ts', retries: 0 },
    ...(visualWanted && visualReady
      ? [
          {
            name: 'visual',
            testMatch: 'visual.pw.ts',
            expect: {
              toHaveScreenshot: {
                maxDiffPixelRatio: 0.002,
                threshold: 0.2,
                animations: 'disabled' as const,
                caret: 'hide' as const,
              },
            },
          },
        ]
      : []),
  ],
});
