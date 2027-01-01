import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  Injector,
  OnInit,
  afterNextRender,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { Subscription, TimeoutError } from 'rxjs';
import { AccountsService } from '../../accounts.service';
import { Callout } from '../../shared/callout';
import { importFailure } from '../../api-error';
import { ImportsService } from '../../imports.service';
import { ImportFailure } from '../../models/import';
import { DialogFrame } from '../../shared/dialog-frame';
import { Dropdown } from '../../shared/dropdown';
import { Stepper } from '../../shared/stepper';
import { UnsavedAsk, UnsavedGuard, guardUnsaved } from '../../shared/unsaved';
import { CommitChoice, Entry, autoChoice } from './entry';
import { ImportCard } from './import-card';
import { IMPORT_STEPS, Imported } from '../../shared/import-summary';

const MAX_FILES = 20;

export interface ImportData {
  account: number | null; // the account the popup was opened from
  done: Imported[]; // filled as statements are imported; the opener says what happened when the popup closes
  // Commits sent and not yet answered. A popup closed before they are leaves them running, so the opener waits.
  saving: number;
  // Set by the opener; called when a commit answers after the popup is gone, with why it was refused if it was.
  late?: (problem?: string) => void;
}

// Reading a file saves nothing, so a refused read says what happened rather than "Not saved".
function readFailure(failure: ImportFailure): string {
  return failure.code === 'not_signed_in'
    ? 'Your session ended before this file was read. Log in, remove it and choose it again.'
    : failure.message;
}

// Import a statement: choose the account and the files, then Import and check reads each one and checks it against
// its running balance. A statement with nothing left to decide is imported at once; any other waits on its card for the
// user's choice (the bank, the account, a failed check, a new account). The popup closes when every file is in, and
// the opener answers with what was added. Back and Close ask first while a read file still waits for an answer.
@Component({
  selector: 'app-import-dialog',
  imports: [Callout, DialogFrame, Dropdown, ImportCard, RouterLink, Stepper, UnsavedAsk],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './import-dialog.scss',
  templateUrl: './import-dialog.html',
})
export class ImportDialog implements OnInit {
  protected readonly data = inject<ImportData>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<void>>(DialogRef);
  private readonly api = inject(ImportsService);
  protected readonly accounts = inject(AccountsService);
  private readonly destroyRef = inject(DestroyRef);
  private gone = false;
  private readonly injector = inject(Injector);
  private readonly cards = viewChild<ElementRef<HTMLElement>>('cards');
  private readonly fileInput = viewChild<ElementRef<HTMLInputElement>>('files');
  private readonly backButton = viewChild<ElementRef<HTMLButtonElement>>('backButtonEl');

  // The account chosen above the files: used for a statement that could go into several, never over what the file
  // itself matched.
  protected readonly account = signal<number | null>(this.data.account);
  protected readonly chosen = signal<File[]>([]);
  protected readonly entries = signal<Entry[]>([]);
  protected readonly leftOut = signal('');
  protected readonly maxFiles = MAX_FILES;
  protected readonly steps = IMPORT_STEPS;
  // Files that were dropped rather than picked: the file field cannot name them itself.
  protected readonly dropped = signal('');
  private nextId = 1;
  // The reads in flight, so that removing a file or closing the popup stops them instead of leaving the server parsing.
  private readonly reads = new Map<number, Subscription>();
  // Files imported without asking; their cards stay out of sight unless something goes wrong.
  private readonly byItself = new Set<number>();

  protected readonly checking = computed(() => this.entries().length > 0);
  protected readonly saving = computed(() => this.entries().some((e) => e.status === 'saving'));

  protected readonly guard = guardUnsaved(() => this.waitingForYou());
  private readonly backAsking = signal(false);
  protected readonly backGuard: UnsavedGuard = {
    asking: this.backAsking,
    close: () => this.startOver(),
    keep: () => {
      this.backAsking.set(false);
      this.backButton()?.nativeElement.focus();
    },
  };

  ngOnInit() {
    this.accounts.load();
    this.destroyRef.onDestroy(() => {
      this.gone = true;
      this.reads.forEach((read) => read.unsubscribe());
    });
  }

  protected pick(event: Event) {
    this.dropped.set('');
    this.take(Array.from((event.target as HTMLInputElement).files ?? []));
  }

  protected drop(event: DragEvent) {
    // Without this the browser opens the file and leaves the app.
    event.preventDefault();
    const files = Array.from(event.dataTransfer?.files ?? []);
    if (!files.length) return;
    const field = this.fileInput()?.nativeElement;
    if (field) field.value = '';
    this.take(files);
    this.dropped.set(this.chosen().map((f) => f.name).join(', '));
  }

  private take(files: File[]) {
    const taken = files.slice(0, MAX_FILES);
    this.leftOut.set(
      files.length > taken.length
        ? `Only ${MAX_FILES} files at a time: ${files.length - taken.length} were left out. Import these, then choose the rest.`
        : '',
    );
    this.chosen.set(taken);
  }

  protected setAccount(event: Event) {
    const value = (event.target as HTMLSelectElement).value;
    this.account.set(value === '' ? null : Number(value));
  }

  protected start(event: Event) {
    event.preventDefault();
    const files = this.chosen();
    if (!files.length) return;
    this.chosen.set([]);
    this.dropped.set('');
    this.entries.set(
      files.map((file): Entry => ({
        id: this.nextId++,
        file,
        status: 'waiting',
        preview: null,
        message: '',
        result: null,
        notSaved: null,
      })),
    );
    this.next();
    // The button that was pressed is gone with the form; focus goes to the first file's card, so the next Tab does not
    // start over from the top of the popup.
    afterNextRender(() => (this.cards()?.nativeElement.querySelector<HTMLElement>('h3') ?? this.cards()?.nativeElement)?.focus(), {
      injector: this.injector,
    });
  }

  // A file that has been read, or needs its password, and that only the user can settle.
  private waitingForYou(): boolean {
    return this.entries().some(
      (e) => e.status === 'password' || (e.status === 'ready' && !this.quietly(e) && e.preview?.rows_new !== 0),
    );
  }

  protected back() {
    if (this.waitingForYou()) this.backAsking.set(true);
    else this.startOver();
  }

  // Back to choosing. What was already imported stays imported, and is still reported when the popup closes.
  private startOver() {
    this.backAsking.set(false);
    this.reads.forEach((read) => read.unsubscribe());
    this.reads.clear();
    this.byItself.clear();
    this.entries.set([]);
    this.leftOut.set('');
    afterNextRender(() => this.fileInput()?.nativeElement.focus(), { injector: this.injector });
  }

  // Start the next waiting file unless one is being read.
  private next() {
    if (this.entries().some((e) => e.status === 'reading')) return;
    const waiting = this.entries().find((e) => e.status === 'waiting');
    if (waiting) this.read(waiting.id);
  }

  private find(id: number): Entry | undefined {
    return this.entries().find((e) => e.id === id);
  }

  private patch(id: number, change: Partial<Entry>) {
    this.entries.update((list) => list.map((e) => (e.id === id ? { ...e, ...change } : e)));
  }

  // The password is used for this request and then forgotten; it is not kept on the entry.
  protected read(id: number, password?: string) {
    const entry = this.find(id);
    if (!entry) return;
    this.patch(id, { status: 'reading', message: '' });
    this.reads.set(id, this.api.preview(entry.file, password).subscribe({
      next: (preview) => {
        this.reads.delete(id);
        this.patch(id, { status: 'ready', preview });
        const choice = autoChoice(preview, this.account());
        if (choice) {
          this.byItself.add(id);
          this.commit(id, choice);
        }
        this.next();
      },
      error: (e: HttpErrorResponse | TimeoutError) => {
        this.reads.delete(id);
        const failure = importFailure(e);
        if (failure.code === 'password_required') {
          this.patch(id, { status: 'password', message: password ? 'That password did not work.' : '' });
        } else {
          this.patch(id, { status: 'failed', message: readFailure(failure) });
        }
        this.next();
      },
    }));
  }

  protected chooseBank(id: number, bank: string) {
    const token = this.find(id)?.preview?.token;
    if (!token) return;
    this.api.refresh(token, bank).subscribe({
      next: (preview) => this.patch(id, { preview, message: '' }),
      error: (e: HttpErrorResponse) => this.patch(id, { status: 'failed', message: readFailure(importFailure(e)) }),
    });
  }

  protected commit(id: number, choice: CommitChoice) {
    const entry = this.find(id);
    const preview = entry?.preview;
    if (!entry || !preview || entry.status !== 'ready') return;
    this.patch(id, { status: 'saving', message: '', notSaved: null });
    this.data.saving++;
    this.api.commit({ token: preview.token, bank: preview.bank ?? undefined, ...choice }).subscribe({
      next: (result) => {
        this.patch(id, { status: 'done', result });
        this.accounts.load();
        this.data.done.push({
          file: entry.file.name,
          account:
            this.accounts.accounts().find((a) => a.id === result.account_id)?.name ?? `Account ${result.account_id}`,
          from: preview.period_from,
          to: preview.period_to,
          result,
        });
        this.data.saving--;
        if (this.gone) this.data.late?.();
        else this.finishIfAllIn();
      },
      error: (e: HttpErrorResponse) => {
        this.byItself.delete(id);
        const failure = importFailure(e);
        this.data.saving--;
        if (this.gone) {
          this.data.late?.(`${entry.file.name} was not saved. ${failure.message}`);
          return;
        }
        if (failure.code === 'preview_expired') {
          this.patch(id, { status: 'failed', message: failure.message });
        } else if (failure.code === 'not_signed_in') {
          this.patch(id, { status: 'ready', message: 'Not saved', notSaved: choice });
        } else {
          this.patch(id, { status: 'ready', message: failure.message });
        }
      },
    });
  }

  protected retry(id: number) {
    const choice = this.find(id)?.notSaved;
    if (choice) this.commit(id, choice);
  }

  protected remove(id: number) {
    this.reads.get(id)?.unsubscribe();
    this.reads.delete(id);
    this.byItself.delete(id);
    this.entries.update((list) => list.filter((e) => e.id !== id));
    this.next();
    this.finishIfAllIn();
  }

  // Nothing is left to read or decide, and something went in: the opener has the answer.
  private finishIfAllIn() {
    const list = this.entries();
    if (list.length > 0 && list.every((e) => e.status === 'done')) this.ref.close();
  }

  // A card is shown for every file that needs the user, and a line for one being imported without asking.
  protected quietly(e: Entry): boolean {
    return this.byItself.has(e.id) && (e.status === 'ready' || e.status === 'saving' || e.status === 'done');
  }
}
