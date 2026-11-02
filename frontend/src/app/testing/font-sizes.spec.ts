import { readdirSync, readFileSync } from 'node:fs';

// Text sizes come from the type variables, so one change moves every page. Each file below still sets
// some sizes in px; the count may only go down, and a file not listed may set none.
const TODAY: Record<string, number> = {
  'app/app.scss': 2,
  'app/pages/accounts/account-detail.scss': 2,
  'app/pages/accounts/account-form.scss': 2,
  'app/pages/accounts/accounts.scss': 4,
  'app/pages/auth/auth-form.scss': 6,
  'app/pages/backup/backup.scss': 2,
  'app/pages/dashboard/dashboard.scss': 5,
  'app/pages/dashboard/line-rows.scss': 1,
  'app/pages/dashboard/totals-chart.ts': 2,
  'app/pages/history/history-detail.scss': 2,
  'app/pages/history/history.scss': 4,
  'app/pages/imports/import-card.scss': 7,
  'app/pages/people/party-dialog.scss': 1,
  'app/pages/people/people.scss': 1,
  'app/pages/recurring/recurring.scss': 4,
  'app/pages/settings/recovery-code.scss': 1,
  'app/pages/settings/settings.scss': 1,
  'app/pages/transfers/possible-misses.scss': 5,
  'app/pages/transfers/transfers.scss': 5,
  'app/relogin-dialog.scss': 1,
  'app/session-warning.scss': 1,
  'app/shared/api-status.ts': 1,
  'app/shared/badge.ts': 1,
  'app/shared/dialog-frame.ts': 1,
  'app/shared/empty-state.ts': 1,
  'app/shared/info.ts': 1,
  'app/shared/link-panel/link-panel.scss': 2,
  'app/shared/nav-links.ts': 1,
  'app/shared/result-dialog.ts': 1,
  'app/shared/similar-panel/similar-panel.scss': 1,
  'app/shared/tx-detail/tx-detail.scss': 7,
  'app/shared/tx-list/tx-list.scss': 2,
  'styles/_controls.scss': 6,
};

// styles.scss is where the type variables are defined.
const DEFINES_THE_SIZES = 'styles.scss';
const RAW_PX = /font-size:\s*[0-9.]+px/g;

function sources(dir: string, root = dir): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = `${dir}/${entry.name}`;
    if (entry.isDirectory()) return sources(path, root);
    const keep = /\.(scss|ts)$/.test(entry.name) && !entry.name.endsWith('.spec.ts');
    return keep ? [path.slice(root.length + 1)] : [];
  });
}

function rawSizes(): Record<string, number> {
  const root = `${process.cwd()}/src`;
  const found: Record<string, number> = {};
  for (const file of sources(root)) {
    if (file === DEFINES_THE_SIZES) continue;
    const count = readFileSync(`${root}/${file}`, 'utf8').match(RAW_PX)?.length ?? 0;
    if (count) found[file] = count;
  }
  return found;
}

describe('font sizes in the styles', () => {
  const found = rawSizes();

  it('sets no raw px size in a file that is not listed', () => {
    const unlisted = Object.keys(found).filter((file) => !(file in TODAY));
    expect(unlisted).toEqual([]);
  });

  it('sets no more raw px sizes than a listed file already does', () => {
    const grown = Object.entries(found).filter(([file, count]) => count > (TODAY[file] ?? 0));
    expect(grown).toEqual([]);
  });

  it('lists only files that still set raw px sizes, with their current count', () => {
    const stale = Object.entries(TODAY).filter(([file, count]) => found[file] !== count);
    expect(stale).toEqual([]);
  });
});
