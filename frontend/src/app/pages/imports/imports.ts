import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { map } from 'rxjs';
import { AccountsService } from '../../accounts.service';
import { ImportsService, importFailure } from '../../imports.service';
import { ImportFailure } from '../../models/import';
import { EmptyState } from '../../shared/empty-state';
import { CommitChoice, Entry } from './entry';
import { ImportCard } from './import-card';

const MAX_FILES = 20;

// Reading a file saves nothing, so a refused read says what happened rather than "Not saved".
function readFailure(failure: ImportFailure): string {
  return failure.code === 'not_signed_in'
    ? 'Your session ended before this file was read. Log in, remove it and choose it again.'
    : failure.message;
}

// Choose statements, read and check each one, then import the ones the user confirms. Files are read one
// at a time; nothing is saved until Import is pressed on a file.
@Component({
  selector: 'app-imports',
  imports: [EmptyState, ImportCard, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './imports.scss',
  templateUrl: './imports.html',
})
export class Imports implements OnInit {
  private readonly api = inject(ImportsService);
  protected readonly accounts = inject(AccountsService);
  // The account the user came from (`?account=` on the address): chosen for a statement that could go into more than
  // one account, never over what the API matched.
  protected readonly preferred = toSignal(
    inject(ActivatedRoute).queryParamMap.pipe(
      map((p) => {
        const id = Number(p.get('account'));
        return Number.isInteger(id) && id > 0 ? id : null;
      }),
    ),
    { initialValue: null },
  );
  protected readonly preferredName = computed(
    () => this.accounts.accounts().find((a) => a.id === this.preferred())?.name ?? null,
  );

  protected readonly entries = signal<Entry[]>([]);
  protected readonly notice = signal(''); // announced when a file is imported
  protected readonly leftOut = signal('');
  protected readonly maxFiles = MAX_FILES;
  private nextId = 1;

  ngOnInit() {
    this.accounts.load();
  }

  protected pick(event: Event) {
    const input = event.target as HTMLInputElement;
    const files = Array.from(input.files ?? []);
    input.value = ''; // the same file can be chosen again
    const room = Math.max(0, MAX_FILES - this.entries().length);
    const taken = files.slice(0, room);
    this.leftOut.set(
      files.length > taken.length
        ? `Only ${MAX_FILES} files at a time: ${files.length - taken.length} were left out. Import or remove some, then choose them again.`
        : '',
    );
    this.entries.update((list) => [
      ...list,
      ...taken.map(
        (file): Entry => ({ id: this.nextId++, file, status: 'waiting', preview: null, message: '', result: null, notSaved: null }),
      ),
    ]);
    this.next();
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
    this.api.preview(entry.file, password).subscribe({
      next: (preview) => {
        this.patch(id, { status: 'ready', preview });
        this.next();
      },
      error: (e: HttpErrorResponse) => {
        const failure = importFailure(e);
        if (failure.code === 'password_required') {
          this.patch(id, { status: 'password', message: password ? 'That password did not work.' : '' });
        } else {
          this.patch(id, { status: 'failed', message: readFailure(failure) });
        }
        this.next();
      },
    });
  }

  protected chooseBank(id: number, bank: string) {
    const token = this.find(id)?.preview?.token;
    if (!token) return;
    this.api.refresh(token, bank).subscribe({
      next: (preview) => this.patch(id, { preview, message: '' }),
      error: (e: HttpErrorResponse) =>
        this.patch(id, { status: 'failed', message: readFailure(importFailure(e)) }),
    });
  }

  protected commit(id: number, choice: CommitChoice) {
    const entry = this.find(id);
    const preview = entry?.preview;
    if (!entry || !preview || entry.status !== 'ready') return;
    this.patch(id, { status: 'saving', message: '', notSaved: null });
    this.api.commit({ token: preview.token, bank: preview.bank ?? undefined, ...choice }).subscribe({
      next: (result) => {
        this.patch(id, { status: 'done', result });
        this.accounts.load();
        this.notice.set(`Imported ${result.rows_new} new ${result.rows_new === 1 ? 'row' : 'rows'} from ${entry.file.name}.`);
      },
      error: (e: HttpErrorResponse) => {
        const failure = importFailure(e);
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
    this.entries.update((list) => list.filter((e) => e.id !== id));
    this.next();
  }
}
