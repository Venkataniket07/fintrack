import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { AccountsService } from '../../accounts.service';
import { CategoriesService } from '../../categories.service';
import { TransactionFilter, TransferFilter } from '../../models/transaction';
import { TxList } from '../../shared/tx-list/tx-list';
import { NO_FILTER, UNCATEGORISED } from '../../transactions.service';

// What the transfer filter offers, in words.
const TRANSFER_OPTIONS: readonly { value: TransferFilter; label: string }[] = [
  { value: '', label: 'All rows' },
  { value: 'none', label: 'Not in a transfer' },
  { value: 'suggested', label: 'Suggested, not yet applied' },
  { value: 'confirmed', label: 'Confirmed' },
];

// The rows of every account, newest first, with the essentials: date, description, category and amount.
// Filters are chosen here and sent to the API by the shared list, which also holds the paging and opens a
// row's full details (narration, balance, category, person, note, transfer) in a dialog.
@Component({
  selector: 'app-transactions',
  imports: [TxList],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './transactions.scss',
  templateUrl: './transactions.html',
})
export class Transactions {
  protected readonly accounts = inject(AccountsService);
  protected readonly cats = inject(CategoriesService);

  protected readonly filter = signal<TransactionFilter>(NO_FILTER);
  protected readonly uncategorised = UNCATEGORISED;
  protected readonly transferOptions = TRANSFER_OPTIONS;
  protected readonly active = computed(() => {
    const f = this.filter();
    return (
      f.account_id !== null ||
      f.date_from !== '' ||
      f.date_to !== '' ||
      f.category !== '' ||
      f.flagged ||
      f.transfer !== ''
    );
  });

  // A filter change starts again from the first page (the list does that when its filter changes).
  protected set(patch: Partial<TransactionFilter>) {
    this.filter.update((f) => ({ ...f, ...patch }));
  }

  protected clear() {
    this.filter.set(NO_FILTER);
  }

  protected pickAccount(e: Event) {
    const value = (e.target as HTMLSelectElement).value;
    this.set({ account_id: value === '' ? null : Number(value) });
  }

  protected pickFrom(e: Event) {
    this.set({ date_from: (e.target as HTMLInputElement).value });
  }

  protected pickTo(e: Event) {
    this.set({ date_to: (e.target as HTMLInputElement).value });
  }

  protected pickCategory(e: Event) {
    this.set({ category: (e.target as HTMLSelectElement).value });
  }

  protected pickTransfer(e: Event) {
    const value = (e.target as HTMLSelectElement).value;
    this.set({ transfer: TRANSFER_OPTIONS.find((o) => o.value === value)?.value ?? '' });
  }

  protected pickFlagged(e: Event) {
    this.set({ flagged: (e.target as HTMLInputElement).checked });
  }
}
