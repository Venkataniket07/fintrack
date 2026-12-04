import { DialogRef } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  InjectionToken,
  afterNextRender,
  computed,
  inject,
} from '@angular/core';
import { AccountsService } from '../../accounts.service';
import { PeopleService } from '../../people.service';
import { IsoDatePipe } from '../date';
import { DialogFrame } from '../dialog-frame';
import { Icon } from '../icon';
import { Money } from '../money';
import { FLAG_TEXT, hueOf, initials } from '../row-text';
import { TxCategory } from './tx-category';
import { TxDetailOffers } from './tx-detail-offers';
import { TxDetailSession } from './tx-detail-session';
import { TxHistory } from './tx-history';
import { TxNote } from './tx-note';
import { TxPerson } from './tx-person';
import { TxPersonSuggestion } from './tx-person-suggestion';
import { TxTransfer } from './tx-transfer';
import { TxTransferSuggestion } from './tx-transfer-suggestion';

export { NOTE_MAX } from './tx-note';

// Provided by the list when it shows the details in its pane instead of a popup.
export const IN_PANE = new InjectionToken<boolean>('tx-detail-in-pane');
export type { TxDetailData } from './tx-detail-session';

// A row's full details. The category, the person and the note are the user's own and are saved at once; the
// rows that look like it are offered and only the ticked ones are changed. "Link to my account" says the row
// moved money between the user's own accounts; nothing is linked until they choose Link. Each of those is its
// own part; they share the row and the line announced after a save through `TxDetailSession`.
@Component({
  selector: 'app-tx-detail',
  imports: [
    DialogFrame,
    Icon,
    IsoDatePipe,
    Money,
    TxCategory,
    TxHistory,
    TxNote,
    TxPerson,
    TxPersonSuggestion,
    TxTransfer,
    TxTransferSuggestion,
  ],
  providers: [TxDetailSession, TxDetailOffers],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.in-pane]': 'inPane' },
  styleUrl: './tx-detail.scss',
  templateUrl: './tx-detail.html',
})
export class TxDetail {
  private readonly session = inject(TxDetailSession);
  private readonly accounts = inject(AccountsService);
  protected readonly offers = inject(TxDetailOffers);
  protected readonly ref = inject<DialogRef<void>>(DialogRef);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  protected readonly inPane = inject(IN_PANE, { optional: true }) ?? false;
  protected readonly back = this.session.data.back;
  protected goBack() {
    const back = this.back;
    if (back) this.session.leave(back);
  }

  protected readonly row = this.session.row;
  protected readonly date = this.session.date;
  protected readonly notice = this.session.notice;
  protected readonly undoApply = this.session.undoApply;
  // Under the fields while nothing has just been saved: whose choice the row's person is.
  protected readonly origin = computed(() => {
    const { person_id: id, person_source: source } = this.session.row();
    return id === null ? '' : source === 'manual' ? 'Person set by you' : source === 'link' ? 'Person linked by you' : '';
  });
  protected readonly accountName = computed(
    () =>
      this.accounts.accounts().find((a) => a.id === this.row().account_id)?.name ??
      'Account ' + this.row().account_id,
  );
  protected readonly signedPaise = computed(() =>
    this.row().direction === 'debit' ? -this.row().amount_paise : this.row().amount_paise,
  );
  // The same line the list shows, so the popup is named as the row that opened it.
  protected readonly title = computed(() => this.row().description || this.row().narration);
  protected readonly flagText = FLAG_TEXT;
  protected readonly balanceBreak = computed(() => this.row().flags.includes('balance-break'));
  // The other flags, each in a line of its own; a balance break has the box above the fields.
  protected readonly otherFlags = computed(() => this.row().flags.filter((f) => f !== 'balance-break'));
  protected readonly initials = initials;
  protected readonly hue = hueOf;

  constructor() {
    inject(PeopleService).load();
    if (this.session.data.moved) afterNextRender(() => this.arrive());
  }

  // Followed from another row: the keyboard and the view start at the top of the new row, as if it had been opened.
  private arrive() {
    const el = this.host.nativeElement;
    // The pane and the popup scroll themselves, so they are not scrolled back by replacing what is inside.
    const scroller = el.closest<HTMLElement>('.pane, .ft-dialog');
    if (scroller) scroller.scrollTop = 0;
    const heading = el.querySelector<HTMLElement>('h2');
    if (!heading) return;
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }

  protected copy() {
    const failed = () => this.notice.set('Could not copy. Select the narration and copy it yourself.');
    if (!navigator.clipboard) {
      failed();
      return;
    }
    navigator.clipboard.writeText(this.row().narration).then(() => this.notice.set('Narration copied.'), failed);
  }
}
