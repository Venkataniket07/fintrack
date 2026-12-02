import { Dialog, DIALOG_DATA } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject, input } from '@angular/core';
import { DialogFrame, FRAME_CONFIG } from './dialog-frame';
import { Icon } from './icon';

export type InfoTopic =
  | 'dashboard'
  | 'transactions'
  | 'recurring'
  | 'transfers'
  | 'people'
  | 'accounts'
  | 'settings'
  | 'own-name'
  | 'own-payee'
  | 'your-payees'
  | 'cash';

interface Info {
  title: string;
  lead: string;
  steps: readonly string[];
  note: string;
}

// What each page is for, in plain words. It stands in for the sub-headers and explainer paragraphs on the pages.
export const INFO: Readonly<Record<InfoTopic, Info>> = {
  dashboard: {
    title: 'About the Overview',
    lead: 'Your money for the dates you pick: what went out, what came in and what you put into investments.',
    steps: [
      'Pick the dates at the top. The arrows move one period back or forward.',
      'Press Spends, Income or Invested above the list. The list and the months chart change to match.',
      'Press a category to see its transactions.',
    ],
    note: 'A total is only as complete as the statements you imported. The Statements imported card shows the days that are missing, and a month with no statement is hatched in the chart, not drawn as ₹0.',
  },
  transactions: {
    title: 'About Transactions',
    lead: 'Every row from your bank statements, newest first.',
    steps: [
      'Use the dates, the chips and the search to find rows.',
      'Press a row to open it. You can change its category, add a note or link a person.',
      'Review shows the rows that still need a look.',
    ],
    note: 'Notes and changes save by themselves.',
  },
  recurring: {
    title: 'About Recurring',
    lead: 'Payments that come again and again, such as rent, a subscription or a SIP, and whether this month’s one has come.',
    steps: [
      'The app looks for the same payee and amount at regular gaps and suggests it under Review.',
      'You say yes or no. Nothing is added by itself.',
      'Each payment is Paid, Due, Missed, Upcoming or No statement.',
    ],
    note: 'Missed means a statement covers that date and the payment is not in it. No statement means we cannot tell, because that statement is not imported yet. Find repeats again looks for new ones.',
  },
  transfers: {
    title: 'About Transfers',
    lead: 'Money you moved between your own accounts. It looks like a spend in one account and income in the other, so the app looks for the pair.',
    steps: [
      'Find transfers looks for a payment out and a payment in with the same amount, a few days apart.',
      'Each suggestion has a score out of 100. The points beside it show why.',
      'Confirm it and both rows leave your spends and income.',
    ],
    note: 'Until you confirm, both rows still count. Confirm your name on the Accounts page first, so the app can tell which rows are yours. ATM withdrawals and cash deposits are suggested against your cash account only when you have exactly one cash account. Possible misses are pairs with no proof. Your answers help check the matcher; a Yes links them.',
  },
  people: {
    title: 'About People & payees',
    lead: 'A payee is the name on a row. A person is who you know it to be.',
    steps: [
      'Add person makes a person. In the same form, tick the payees that are theirs, for example everything paid to “A Rao” for Asha Rao. Search them by name, UPI ID or narration.',
      'Payees are listed below the people. Narrow them with the chips, or search by name, UPI ID or narration. Press any name to rename it, link payees to it or merge it.',
      'When two payees look like one business, May be one offers to merge them. You decide, and you can undo it.',
    ],
    note: 'A person never changes category totals. Totals here include transfers and investments.',
  },
  accounts: {
    title: 'About Accounts',
    lead: 'The bank accounts you import statements for.',
    steps: [
      'Add an account, then import its statements.',
      'The balance check compares each statement with its running balance.',
      'Say whether the name on a statement is yours, and whether a payee on your transfers is you.',
    ],
    note: 'Your name and the payees you say are you help the matcher find transfers between your accounts. A person’s payee is never counted as yours. ATM withdrawals and cash deposits are suggested against your cash account only when you have exactly one.',
  },
  'own-name': {
    title: 'About Is this your name?',
    lead: 'A statement carries the name of its holder. Say whether that name is yours.',
    steps: [
      'A name shows up here when an account’s statement is in a name you have not answered for.',
      'Yes, that’s me lets transfers between your accounts be suggested from it. No leaves it out.',
    ],
    note: 'Nothing is linked without your say-so.',
  },
  'own-payee': {
    title: 'About Is this payee you?',
    lead: 'A payee on a transfer you confirmed may be you, for example your own name at another bank.',
    steps: [
      'A payee shows up here when it is on a transfer you confirmed.',
      'Yes, it’s me reads money to or from it as your own. No keeps it as someone else and it is not asked again.',
      'A payee that is not listed can be chosen from the list, then press It’s me.',
    ],
    note: 'A person’s payee never counts as you.',
  },
  'your-payees': {
    title: 'About Your payees',
    lead: 'The payees you said are you.',
    steps: [
      'Money to or from these payees is read as your own, so it is not counted as spending or income.',
      'Undo takes one back, and it is asked about again.',
    ],
    note: 'A person’s payee never counts here.',
  },
  cash: {
    title: 'About Track cash',
    lead: 'A cash account lets ATM withdrawals and cash deposits be read as money moving, not as spending or income.',
    steps: [
      'Add a cash account.',
      'ATM withdrawals and cash deposits are then suggested against it on the Transfers page.',
    ],
    note: 'Suggested only while you have exactly one cash account, because we cannot tell which one you mean when there are two. Nothing is linked without your say-so.',
  },
  settings: {
    title: 'About Settings',
    lead: 'How you sign in, how long a session lasts and your backups.',
    steps: [
      'Pick an area on the left.',
      'Every button opens a small window. Nothing changes until you confirm there.',
    ],
    note: 'Your data stays on this computer.',
  },
};

// The "i" button next to a page title.
@Component({
  selector: 'app-info',
  imports: [Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    button {
      width: max(36px, var(--ft-touch-min));
      min-height: max(36px, var(--ft-touch-min));
      padding: 0;
      justify-content: center;
      border-color: transparent;
      color: var(--ft-text-2);
    }
  `,
  template: `
    <button type="button" [attr.aria-label]="label()" aria-haspopup="dialog" (click)="open($event)">
      <app-icon name="info" />
    </button>
  `,
})
export class InfoButton {
  readonly topic = input.required<InfoTopic>();
  private readonly dialogs = inject(Dialog);

  protected label() {
    return INFO[this.topic()].title;
  }

  protected open(e: Event) {
    this.dialogs.open(InfoDialog, {
      ...FRAME_CONFIG,
      restoreFocus: e.currentTarget instanceof HTMLElement ? e.currentTarget : true,
      data: INFO[this.topic()],
    });
  }
}

@Component({
  selector: 'app-info-dialog',
  imports: [DialogFrame],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    p {
      margin: 0;
    }
    .lead {
      margin-bottom: 16px;
    }
    h3 {
      margin: 16px 0 8px;
      font-size: var(--ft-fs-body);
    }
    ol {
      margin: 0;
      padding-left: 20px;
    }
    li + li {
      margin-top: 6px;
    }
    .note {
      color: var(--ft-text-2);
    }
  `,
  template: `
    <app-dialog-frame [title]="info.title">
      <p class="lead">{{ info.lead }}</p>
      <h3>How it works</h3>
      <ol>
        @for (step of info.steps; track $index) {
          <li>{{ step }}</li>
        }
      </ol>
      <h3>Good to know</h3>
      <p class="note">{{ info.note }}</p>
    </app-dialog-frame>
  `,
})
export class InfoDialog {
  protected readonly info = inject<Info>(DIALOG_DATA);
}
