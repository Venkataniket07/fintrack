import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  afterNextRender,
  computed,
  effect,
  input,
  output,
  signal,
  viewChild,
} from '@angular/core';
import { Account, AccountKind, AccountValues } from '../../models/account';
import { Dropdown } from '../../shared/dropdown';

export const KIND_LABEL: Record<AccountKind, string> = {
  savings: 'Savings',
  current: 'Current',
  deposit: 'Deposit',
  cash: 'Cash',
  credit_card: 'Credit card',
};

const ALL_KINDS = Object.keys(KIND_LABEL) as AccountKind[];
const PARENT_KINDS: AccountKind[] = ['savings', 'current']; // what a deposit can be swept from
const FULL_NUMBER = /\d{5,}/; // more digits than the last four: not a masked number

let nextId = 0;

// Create or edit one account. It validates and emits the values; the caller saves them (the Accounts page
// on the accounts API, the import screen as part of a commit) and reports a failure back through `error`.
// Kind and bank are fixed once an account exists, so for `account` they are text, not inputs.
@Component({
  selector: 'app-account-form',
  imports: [Dropdown],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './account-form.scss',
  templateUrl: './account-form.html',
})
export class AccountForm {
  readonly account = input<Account | null>(null); // set: edit this account
  readonly initial = input<Partial<AccountValues>>({}); // a new account starts from these
  readonly kinds = input<AccountKind[]>(ALL_KINDS); // the kinds a new account may have
  readonly parents = input<Account[]>([]); // every account; a deposit's parent is picked from these
  readonly bankHints = input<string[]>([]);
  // The bank and number were read from a statement: shown as text and sent as given, not edited.
  readonly fromStatement = input(false);
  readonly busy = input(false);
  readonly error = input(''); // why the caller could not save
  readonly submitted = output<AccountValues>();
  readonly cancelled = output<void>();

  protected readonly id = `account-form-${nextId++}`;
  protected readonly kind = signal<AccountKind>('savings');
  protected readonly name = signal('');
  protected readonly bank = signal('');
  protected readonly number = signal('');
  protected readonly parent = signal('');
  protected readonly tried = signal(false); // show the field errors only after a send

  private readonly nameInput = viewChild<ElementRef<HTMLInputElement>>('nameInput');
  private readonly numberInput = viewChild<ElementRef<HTMLInputElement>>('numberInput');

  protected readonly editing = computed(() => this.account() !== null);
  protected readonly currentKind = computed(() => this.account()?.kind ?? this.kind());
  protected readonly kindOptions = computed(() =>
    this.kinds().map((value) => ({ value, label: KIND_LABEL[value] })),
  );
  protected readonly parentOptions = computed(() =>
    this.parents().filter((a) => PARENT_KINDS.includes(a.kind) && a.id !== this.account()?.id),
  );
  protected readonly hasParent = computed(() => this.currentKind() === 'deposit');
  protected readonly hasBank = computed(() => this.currentKind() !== 'cash');
  protected readonly nameError = computed(() => (this.name().trim() ? '' : 'Enter a name.'));
  protected readonly numberError = computed(() =>
    !this.fromStatement() && FULL_NUMBER.test(this.number())
      ?'Enter only the last 4 digits, for example XXXX1234. The full number is not kept.'
      : '',
  );
  protected readonly problem = computed(() => this.nameError() || this.numberError());

  constructor() {
    // Reset the fields when a different account, or a new set of starting values, arrives.
    effect(() => {
      const a = this.account();
      const start = this.initial();
      const allowed = this.kinds();
      this.tried.set(false);
      if (a) {
        this.name.set(a.name);
        this.number.set(a.account_no_masked ?? '');
        this.parent.set(a.parent_account_id === null ? '' : String(a.parent_account_id));
        return;
      }
      const kind = start.kind ?? allowed[0] ?? 'savings';
      this.kind.set(kind);
      this.name.set(start.name ?? '');
      this.bank.set(start.bank ?? '');
      this.number.set(start.account_no_masked ?? '');
      this.parent.set(start.parent_account_id == null ? '' : String(start.parent_account_id));
    });
    afterNextRender(() => this.nameInput()?.nativeElement.focus());
  }

  protected kindLabel(kind: AccountKind): string {
    return KIND_LABEL[kind];
  }

  protected typed(field: 'name' | 'bank' | 'number' | 'parent', event: Event) {
    const value = (event.target as HTMLInputElement | HTMLSelectElement).value;
    this[field].set(value);
  }

  protected pickKind(event: Event) {
    this.kind.set((event.target as HTMLSelectElement).value as AccountKind);
    if (this.kind() !== 'deposit') this.parent.set('');
  }

  protected submit(event: Event) {
    event.preventDefault();
    if (this.busy()) return;
    this.tried.set(true);
    if (this.problem()) {
      (this.nameError() ? this.nameInput() : this.numberInput())?.nativeElement.focus();
      return;
    }
    const a = this.account();
    const kind = a?.kind ?? this.kind();
    const given = this.fromStatement() && !a ? this.initial() : null; // what the statement said
    const bank = a ? a.bank : given ? (given.bank ?? null) : kind === 'cash' ? null : tidy(this.bank());
    this.submitted.emit({
      kind,
      name: tidy(this.name()) ?? '',
      bank,
      account_no_masked: given ? (given.account_no_masked ?? null) : tidy(this.number()),
      parent_account_id: kind === 'deposit' && this.parent() ? Number(this.parent()) : null,
    });
  }
}

// Collapse runs of spaces; blank becomes null.
function tidy(text: string): string | null {
  return text.split(/\s+/).filter(Boolean).join(' ') || null;
}
