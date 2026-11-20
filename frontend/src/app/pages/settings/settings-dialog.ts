import { DIALOG_DATA, Dialog, DialogRef } from '@angular/cdk/dialog';
import { ComponentType } from '@angular/cdk/overlay';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { PasswordInfo, RecoveryState, SessionLimits } from '../../models/settings';
import { HealthService } from '../../health.service';
import { HistoryService } from '../../history.service';
import { SettingsService, StorageUsage } from '../../settings.service';
import { formatIsoDate, localDay } from '../../shared/date';
import { DialogFrame, FRAME_CONFIG } from '../../shared/dialog-frame';
import { InfoButton } from '../../shared/info';
import { EraseAll } from './erase-all';
import { LimitsDialog } from './limits-dialog';
import { PasswordDialog } from './password-dialog';
import { RecoveryDialog } from './recovery-dialog';
import { RestoreDialog } from './restore-dialog';
import { SealedBackup } from './sealed-backup';
import { StoredStatements } from './stored-statements';
import { ImportLauncher } from '../../shared/open-import';
import { LoadFailure } from '../../shared/load-failure';

export type SettingsArea = 'security' | 'sessions' | 'data' | 'about';

export interface SettingsData {
  area: SettingsArea;
}

interface Download {
  title: string;
  href: string;
  label: string;
  what: string;
  note: string;
}

// The three downloads of the backup API. They are plain links: the browser sends the session cookie and saves the file
// under the name the API gives it, so a large file is never held in the page.
const DOWNLOADS: readonly Download[] = [
  {
    title: 'Backup',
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
    note: 'Opens in Excel.',
  },
  {
    title: 'Export for moving the data',
    href: '/api/backup/export.json',
    label: 'Download the export (JSON)',
    what: 'Every table with its ids, for loading into a new, empty database.',
    note: 'It has no password hash and no statement files.',
  },
];

const MINUTE = 60;
const HOUR = 3600;

function plural(n: number, one: string): string {
  return `${n} ${n === 1 ? one : `${one}s`}`;
}

// 600 is "10 minutes", 43,200 is "12 hours".
function duration(seconds: number): string {
  return seconds % HOUR === 0 ? plural(seconds / HOUR, 'hour') : plural(Math.round(seconds / MINUTE), 'minute');
}

// Opened from the profile menu. A list of areas on the left and one card on the right; every setting is a row, and
// a button on the row opens a small popup of its own where the change is made.
@Component({
  selector: 'app-settings-dialog',
  imports: [LoadFailure, DialogFrame, InfoButton],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './settings-dialog.scss',
  templateUrl: './settings-dialog.html',
})
export class SettingsDialog {
  protected readonly areas = [
    { id: 'security', label: 'Security' },
    { id: 'sessions', label: 'Sessions' },
    { id: 'data', label: 'Backup & data' },
    { id: 'about', label: 'About' },
  ] as const;
  protected readonly downloads = DOWNLOADS;
  protected readonly host = window.location.host;
  protected readonly health = inject(HealthService);

  private readonly dialog = inject(Dialog);
  private readonly ref = inject<DialogRef<void>>(DialogRef);
  private readonly svc = inject(SettingsService);
  private readonly history = inject(HistoryService);
  protected readonly importer = inject(ImportLauncher);
  private readonly start = inject<SettingsData | null>(DIALOG_DATA, { optional: true });

  protected readonly area = signal<SettingsArea>(this.start?.area ?? 'security');
  protected readonly recovery = signal<RecoveryState | null>(null);
  protected readonly recoveryFailed = signal(false);
  protected readonly storage = signal<StorageUsage | null>(null);
  protected readonly storageFailed = signal(false);
  protected readonly storageText = computed(() => {
    const usage = this.storage();
    if (!usage) return '';
    const size = (bytes: number) =>
      bytes < 1024
        ? `${bytes} B`
        : bytes < 1024 * 1024
          ? `${(bytes / 1024).toFixed(1)} KiB`
          : bytes < 1024 * 1024 * 1024
            ? `${(bytes / (1024 * 1024)).toFixed(1)} MiB`
            : `${(bytes / (1024 * 1024 * 1024)).toFixed(1)} GiB`;
    return `${size(usage.used_bytes)} of ${size(usage.limit_bytes)} used · ${usage.files} ${usage.files === 1 ? 'file' : 'files'}`;
  });
  private readonly password = signal<PasswordInfo | null>(null);
  protected readonly passwordDate = computed(() => {
    const at = this.password()?.changed_at;
    return at ? formatIsoDate(localDay(at)) : '';
  });
  private readonly limits = signal<SessionLimits | null>(null);
  protected readonly idleText = computed(() => this.text(this.limits()?.idle_seconds));
  protected readonly longestText = computed(() => this.text(this.limits()?.max_seconds));

  constructor() {
    this.loadPassword();
    this.loadRecovery();
    this.loadLimits();
    this.loadStorage();
  }

  protected loadRecovery() {
    this.recoveryFailed.set(false);
    this.svc.recovery().subscribe({
      next: (s) => this.recovery.set(s),
      error: () => this.recoveryFailed.set(true),
    });
  }

  protected loadStorage() {
    this.storageFailed.set(false);
    this.svc.storageUsage().subscribe({
      next: (usage) => this.storage.set(usage),
      error: () => this.storageFailed.set(true),
    });
  }

  protected deleteStatements(e: Event) {
    this.open(StoredStatements, e, (removed) => {
      this.loadStorage();
      if (removed) this.history.load(true);
    });
  }

  private loadPassword() {
    this.svc.passwordInfo().subscribe({ next: (p) => this.password.set(p), error: () => undefined });
  }

  private loadLimits() {
    this.svc.sessionLimits().subscribe({ next: (l) => this.limits.set(l), error: () => undefined });
  }

  private text(seconds: number | undefined): string {
    return seconds === undefined ? '–' : duration(seconds);
  }

  protected madeOn(created: string): string {
    return formatIsoDate(localDay(created));
  }

  protected changePassword(e: Event) {
    this.open(PasswordDialog, e, () => this.loadPassword());
  }

  protected recoveryCode(e: Event) {
    this.open(RecoveryDialog, e, () => this.loadRecovery());
  }

  protected changeLimits(e: Event) {
    this.open(LimitsDialog, e, () => this.loadLimits());
  }

  protected restore(e: Event) {
    this.open(RestoreDialog, e);
  }

  protected sealedBackup(e: Event) {
    this.open(SealedBackup, e);
  }

  protected eraseAll(e: Event) {
    this.open(EraseAll, e);
  }

  // The popup the row opens sits over this one; focus goes back to the row's button when it closes.
  private open<T>(component: ComponentType<T>, e: Event, after?: (result: unknown) => void) {
    const opener = e.currentTarget as HTMLElement;
    const ref = this.dialog.open(component, { ...FRAME_CONFIG, restoreFocus: opener });
    if (after) ref.closed.subscribe(after);
  }

  // The Import popup replaces this one.
  protected importStatement() {
    this.ref.close();
    void this.importer.open();
  }

  // A link to another page leaves the popup, which would otherwise stay open over it.
  protected leave() {
    this.ref.close();
  }
}
