import { ChangeDetectionStrategy, Component } from '@angular/core';
import { Icon } from '../../shared/icon';

interface Download {
  title: string;
  href: string;
  label: string;
  what: string;
  note: string;
}

// The three downloads of the backup API. They are plain links: the browser sends the session cookie
// and saves the file under the name the API gives it, so a large file is never held in the page.
const DOWNLOADS: readonly Download[] = [
  {
    title: 'Full backup',
    href: '/api/backup/zip',
    label: 'Download the backup (zip)',
    what: 'The database, every stored statement file and the transactions as a CSV, in one zip.',
    note: 'Keep it as private as the database: it holds your password hash and your statements.',
  },
  {
    title: 'Transactions as a spreadsheet',
    href: '/api/backup/transactions.csv',
    label: 'Download the transactions (CSV)',
    what: 'One row per transaction, with plain rupee amounts. Confirmed and suggested transfers are marked, not removed.',
    note: 'Opens in Excel. Totals here match the dashboard once you leave out the confirmed transfers.',
  },
  {
    title: 'Export for moving the data',
    href: '/api/backup/export.json',
    label: 'Download the export (JSON)',
    what: 'Every table with its ids, for loading into a new, empty database.',
    note: 'It has no password hash and no statement files. Large data can take several seconds to prepare.',
  },
];

// Backups and exports. Nothing here changes any data. A file is loaded back with a command, not on this screen.
@Component({
  selector: 'app-backup',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './backup.scss',
  templateUrl: './backup.html',
})
export class Backup {
  protected readonly downloads = DOWNLOADS;
}
