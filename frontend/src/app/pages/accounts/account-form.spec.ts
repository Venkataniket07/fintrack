import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Account, AccountKind, AccountValues } from '../../models/account';
import { account } from '../../testing/account-fixture';
import { AccountForm } from './account-form';

describe('AccountForm', () => {
  let fixture: ComponentFixture<AccountForm>;
  let submitted: AccountValues[];
  let cancelled: number;

  beforeEach(async () => {
    await TestBed.configureTestingModule({ imports: [AccountForm] }).compileComponents();
    fixture = TestBed.createComponent(AccountForm);
    submitted = [];
    cancelled = 0;
    fixture.componentInstance.submitted.subscribe((v) => submitted.push(v));
    fixture.componentInstance.cancelled.subscribe(() => cancelled++);
    fixture.detectChanges();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => root().textContent?.replace(/\s+/g, ' ') ?? '';
  // The control a visible label points at; null when the form has no such field.
  const field = (label: string) => {
    const id = [...root().querySelectorAll('label')].find((l) => l.textContent?.trim() === label)?.htmlFor;
    return id ? root().querySelector<HTMLInputElement | HTMLSelectElement>(`#${id}`) : null;
  };
  const buttons = () => [...root().querySelectorAll('button:not(.sel-btn)')].map((b) => b.textContent?.trim());

  function type(label: string, value: string) {
    const el = field(label)!;
    el.value = value;
    el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? 'change' : 'input'));
    fixture.detectChanges();
  }

  function send() {
    root().querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
    fixture.detectChanges();
  }

  function set(name: string, value: unknown) {
    fixture.componentRef.setInput(name, value);
    fixture.detectChanges();
  }

  describe('new account', () => {
    it('asks for type, bank, name and number, and offers Create account', () => {
      for (const label of ['Type', 'Bank', 'Name', 'Account number (last digits)']) {
        expect(field(label), label).not.toBeNull();
      }
      expect(buttons()).toEqual(['Create account', 'Cancel']);
    });

    it('offers every kind by default and only the allowed ones when told', () => {
      const options = () => [...field('Type')!.querySelectorAll('option')].map((o) => o.textContent?.trim());
      expect(options()).toEqual(['Savings', 'Current', 'Deposit', 'Cash', 'Credit card']);
      set('kinds', ['savings', 'current', 'credit_card'] satisfies AccountKind[]);
      expect(options()).toEqual(['Savings', 'Current', 'Credit card']);
    });

    it('starts from the values it is given', () => {
      set('initial', { kind: 'credit_card', name: 'Test Card', bank: 'HDFC', account_no_masked: 'XXXX0009' });
      expect(field('Type')!.value).toBe('credit_card');
      expect(field('Name')!.value).toBe('Test Card');
      expect(field('Bank')!.value).toBe('HDFC');
      expect(field('Account number (last digits)')!.value).toBe('XXXX0009');
    });

    it('sends nothing and says why when the name is blank', () => {
      type('Name', '   ');
      send();
      expect(submitted).toEqual([]);
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('Enter a name');
      expect(field('Name')!.getAttribute('aria-invalid')).toBe('true');
    });

    it('sends the values with spaces tidied and blanks as null', () => {
      type('Name', '  Test   Savings ');
      type('Bank', ' HDFC ');
      send();
      expect(submitted).toEqual([
        { kind: 'savings', name: 'Test Savings', bank: 'HDFC', account_no_masked: null, parent_account_id: null },
      ]);
    });

    it('keeps the number it is given', () => {
      type('Name', 'Test Savings');
      type('Account number (last digits)', 'XXXX0001');
      send();
      expect(submitted[0].account_no_masked).toBe('XXXX0001');
    });

    it('refuses a full account number: only the last four digits are kept', () => {
      type('Name', 'Test Savings');
      type('Account number (last digits)', '123456789012');
      send();
      expect(submitted).toEqual([]);
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('last 4 digits');
    });

    it('accepts four digits with or without a mask', () => {
      type('Name', 'Test Savings');
      type('Account number (last digits)', '0001');
      send();
      expect(submitted.length).toBe(1);
    });

    it('has no bank for cash', () => {
      type('Bank', 'HDFC');
      type('Name', 'Wallet');
      type('Type', 'cash');
      expect(field('Bank')).toBeNull();
      send();
      expect(submitted).toEqual([
        { kind: 'cash', name: 'Wallet', bank: null, account_no_masked: null, parent_account_id: null },
      ]);
    });

    it('asks which account a deposit sweeps from, savings and current only', () => {
      set('parents', [
        account({ id: 1, name: 'Test SBI Savings' }),
        account({ id: 2, kind: 'current', name: 'Test SBI Current' }),
        account({ id: 3, kind: 'credit_card', name: 'Test Card' }),
        account({ id: 4, kind: 'deposit', name: 'Test MOD' }),
      ] satisfies Account[]);
      expect(field('Sweeps from')).toBeNull();
      type('Type', 'deposit');
      const options = [...field('Sweeps from')!.querySelectorAll('option')].map((o) => o.textContent?.trim());
      expect(options).toEqual(['Not linked', 'Test SBI Savings', 'Test SBI Current']);
      type('Name', 'Test SBI MOD');
      type('Sweeps from', '1');
      send();
      expect(submitted[0].kind).toBe('deposit');
      expect(submitted[0].parent_account_id).toBe(1);
    });

    it('drops the parent when the kind changes away from deposit', () => {
      set('parents', [account({ id: 1 })]);
      type('Type', 'deposit');
      type('Sweeps from', '1');
      type('Type', 'savings');
      type('Name', 'Test Savings');
      send();
      expect(submitted[0].parent_account_id).toBeNull();
    });

    it('cancels without sending', () => {
      [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Cancel')!.click();
      expect(cancelled).toBe(1);
      expect(submitted).toEqual([]);
    });

    it('shows the reason the server gave and stays open', () => {
      set('error', 'parent account not found');
      expect(root().querySelector('[role="alert"]')?.textContent).toContain('parent account not found');
    });

    it('cannot be sent twice while saving', () => {
      set('busy', true);
      const create = [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Create account');
      expect(create!.disabled).toBe(true);
      type('Name', 'Test Savings');
      send();
      expect(submitted).toEqual([]);
    });
  });

  describe('proposed from a statement', () => {
    beforeEach(() => {
      set('kinds', ['savings', 'current', 'credit_card'] satisfies AccountKind[]);
      set('initial', { name: 'HDFC savings ending 0001', bank: 'HDFC', account_no_masked: 'XXXX0001' });
      set('fromStatement', true);
    });

    it('shows the bank and number as read from the statement, not as inputs', () => {
      expect(field('Bank')).toBeNull();
      expect(field('Account number (last digits)')).toBeNull();
      expect(text()).toContain('HDFC');
      expect(text()).toContain('XXXX0001');
      expect(text()).toContain('from the statement');
      expect(field('Name')!.value).toBe('HDFC savings ending 0001');
    });

    it('lets the name and type be changed and sends the statement bank and number with them', () => {
      type('Name', 'Test Joint Account');
      type('Type', 'current');
      send();
      expect(submitted).toEqual([
        { kind: 'current', name: 'Test Joint Account', bank: 'HDFC', account_no_masked: 'XXXX0001', parent_account_id: null },
      ]);
    });

    it('has a number-less statement without the number line', () => {
      set('initial', { name: 'SBI savings', bank: 'SBI', account_no_masked: null });
      expect(text()).not.toContain('Account number');
    });

    it('offers Use this account instead of Create account', () => {
      expect(buttons()).toEqual(['Use this account', 'Cancel']);
    });
  });

  describe('existing account', () => {
    const deposit = () =>
      account({ id: 2, kind: 'deposit', name: 'Test MOD', bank: 'SBI', account_no_masked: null, parent_account_id: 1 });

    beforeEach(() => {
      set('parents', [account({ id: 1, name: 'Test SBI Savings' })]);
      set('account', deposit());
    });

    it('shows type and bank as fixed text, not as inputs', () => {
      expect(field('Type')).toBeNull();
      expect(field('Bank')).toBeNull();
      expect(text()).toContain('Deposit');
      expect(text()).toContain('SBI');
      expect(text()).toContain('cannot be changed');
      expect(buttons()).toEqual(['Save changes', 'Cancel']);
    });

    it('starts from the saved name, number and parent', () => {
      expect(field('Name')!.value).toBe('Test MOD');
      expect(field('Account number (last digits)')!.value).toBe('');
      expect(field('Sweeps from')!.value).toBe('1');
    });

    it('sends the changes with the fixed kind and bank unchanged', () => {
      type('Name', 'Test MOD Renamed');
      type('Account number (last digits)', 'XXXX0002');
      type('Sweeps from', '');
      send();
      expect(submitted).toEqual([
        { kind: 'deposit', name: 'Test MOD Renamed', bank: 'SBI', account_no_masked: 'XXXX0002', parent_account_id: null },
      ]);
    });

    it('does not offer a parent for an account that is not a deposit', () => {
      set('account', account({ id: 1, name: 'Test SBI Savings' }));
      expect(field('Sweeps from')).toBeNull();
    });
  });
});
