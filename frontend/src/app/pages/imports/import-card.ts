import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  input,
  output,
  signal,
  viewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { Account, AccountKind, AccountValues } from '../../models/account';
import { FooterCheck } from '../../models/import';
import { IsoDatePipe, localDay } from '../../shared/date';
import { Dropdown } from '../../shared/dropdown';
import { Money } from '../../shared/money';
import { Callout } from '../../shared/callout';
import { Icon } from '../../shared/icon';
import { AccountForm } from '../../shared/account-form';
import { CommitChoice, Entry } from './entry';

const STATEMENT_KINDS: AccountKind[] = ['savings', 'current', 'credit_card'];
const SHOWN_BREAKS = 10;

interface Option {
  id: number;
  name: string;
  number: string | null;
  duplicates: number; // rows of this file the account already has
}

interface NewAccount {
  kind: AccountKind;
  name: string;
}

// One chosen statement: what was read from it, what will happen, and the decision. It saves nothing; it
// emits the decision and the page does the request.
@Component({
  selector: 'app-import-card',
  imports: [AccountForm, Callout, Dropdown, Icon, IsoDatePipe, Money, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './import-card.scss',
  templateUrl: './import-card.html',
})
export class ImportCard {
  readonly entry = input.required<Entry>();
  readonly accounts = input<Account[]>([]);
  // The account the user came from; chosen when the statement could go into several and it is one of them.
  readonly preferred = input<number | null>(null);
  readonly unlock = output<string>(); // the password for an encrypted PDF; used once, never kept
  readonly bankChosen = output<string>();
  readonly confirm = output<CommitChoice>();
  readonly retry = output<void>(); // send the refused decision once more
  readonly dismiss = output<void>();

  protected readonly kinds = STATEMENT_KINDS;
  protected readonly day = localDay;
  protected readonly picked = signal<number | 'new' | null>(null);
  private readonly edited = signal<NewAccount | null>(null); // the proposal as the user changed it
  protected readonly editingNew = signal(false);
  protected readonly takeDeposit = signal(true);
  protected readonly allBreaks = signal(false);
  private readonly password = viewChild<ElementRef<HTMLInputElement>>('password');

  protected readonly preview = computed(() => this.entry().preview);
  protected readonly fail = computed(() => this.preview()?.balance.status === 'fail');
  protected readonly proposal = computed(() => this.preview()?.account.proposal ?? null);
  protected readonly newAccount = computed<NewAccount | null>(() => {
    const p = this.proposal();
    return this.edited() ?? (p ? { kind: p.kind, name: p.name } : null);
  });
  // The accounts this statement can go into: the matched one, or those the API offers.
  protected readonly options = computed<Option[]>(() => {
    const a = this.preview()?.account;
    if (!a) return [];
    if (a.status === 'matched' && a.account_id !== null) {
      const found = this.accounts().find((x) => x.id === a.account_id);
      return [
        {
          id: a.account_id,
          name: found?.name ?? `Account ${a.account_id}`,
          number: found?.account_no_masked ?? null,
          duplicates: this.preview()?.rows_duplicate ?? 0,
        },
      ];
    }
    return a.candidates.map((c) => ({
      id: c.account_id,
      name: c.name,
      number: c.account_no_masked,
      duplicates: c.rows_duplicate,
    }));
  });
  // Nothing is chosen for the user unless the API matched one account, proposed the only possibility, or the user came
  // from one of the accounts it offers.
  protected readonly selected = computed<number | 'new' | null>(() => {
    const a = this.preview()?.account;
    const mine = this.picked();
    if (mine !== null) return mine;
    if (a?.status === 'matched') return a.account_id;
    if (a?.status === 'proposed') return 'new';
    const wanted = this.preferred();
    if (a?.status === 'choose' && wanted !== null && this.options().some((o) => o.id === wanted)) return wanted;
    return null;
  });
  protected readonly counts = computed(() => {
    const p = this.preview();
    const s = this.selected();
    if (!p || s === null) return null;
    if (s === 'new') return { fresh: p.rows, duplicate: 0 };
    const o = this.options().find((x) => x.id === s);
    return o ? { fresh: p.rows - o.duplicates, duplicate: o.duplicates } : null;
  });
  protected readonly nothingNew = computed(
    () => this.preview()?.already_imported != null && this.counts()?.fresh === 0,
  );
  protected readonly canImport = computed(
    () =>
      this.entry().status === 'ready' &&
      this.preview()?.bank != null &&
      this.counts() !== null &&
      !this.nothingNew(),
  );
  protected readonly shownBreaks = computed(() => {
    const all = this.preview()?.balance.breaks ?? [];
    return this.allBreaks() ? all : all.slice(0, SHOWN_BREAKS);
  });

  constructor() {
    // A new preview (another bank, say) starts the decisions again.
    effect(() => {
      this.preview();
      this.picked.set(null);
      this.edited.set(null);
      this.editingNew.set(false);
      this.takeDeposit.set(true);
    });
  }

  protected accountName(id: number): string {
    return this.accounts().find((a) => a.id === id)?.name ?? `Account ${id}`;
  }

  protected depositName(): string {
    const d = this.preview()?.deposit;
    if (!d) return '';
    if (d.account_id !== null) return this.accountName(d.account_id);
    return d.proposal?.name ?? 'a deposit account';
  }

  protected isCount(c: FooterCheck): boolean {
    return c.name.endsWith('count');
  }

  protected plural(n: number, one: string, many: string): string {
    return n === 1 ? one : many;
  }

  protected chooseBank(event: Event) {
    const bank = (event.target as HTMLSelectElement).value;
    if (bank) this.bankChosen.emit(bank);
  }

  protected useNew(values: AccountValues) {
    this.edited.set({ kind: values.kind, name: values.name });
    this.editingNew.set(false);
    this.picked.set('new');
  }

  protected open(event: Event) {
    event.preventDefault();
    const field = this.password()?.nativeElement;
    if (!field?.value) return;
    const value = field.value;
    field.value = '';
    this.unlock.emit(value);
  }

  protected send(acceptBreaks: boolean) {
    const p = this.preview();
    const s = this.selected();
    const counts = this.counts();
    if (!p || s === null || !counts || !this.canImport()) return;
    const deposit = p.deposit;
    const choice: CommitChoice = {
      accept_breaks: acceptBreaks,
      skip_deposit: deposit !== null && !deposit.ambiguous && !this.takeDeposit(),
      expected_rows_new: counts.fresh,
    };
    if (s === 'new') {
      const n = this.newAccount();
      if (!n) return;
      choice.new_account = n;
    } else {
      choice.account_id = s;
    }
    this.confirm.emit(choice);
  }
}
