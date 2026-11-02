import { DialogRef } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, ElementRef, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { AccountsService } from '../../accounts.service';
import { TransfersService } from '../../transfers.service';
import { formatIsoDate } from '../date';
import { Icon } from '../icon';
import { LinkPanel, LinkedEvent } from '../link-panel/link-panel';
import { markText } from '../row-text';
import { TxDetailSession } from './tx-detail-session';

// Whether the row moved money between the user's own accounts. "Link to my account" says it did; nothing is
// linked until they choose Link, and Undo removes the link just made.
@Component({
  selector: 'app-tx-transfer',
  imports: [Icon, LinkPanel, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './tx-transfer.scss',
  templateUrl: './tx-transfer.html',
})
export class TxTransfer {
  private readonly session = inject(TxDetailSession);
  private readonly ref = inject<DialogRef<void>>(DialogRef);
  private readonly transfers = inject(TransfersService);
  private readonly accounts = inject(AccountsService);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly row = this.session.row;
  protected readonly date = this.session.date;
  protected readonly unsaved = this.session.unsaved;
  protected readonly undoLink = this.session.undoLink;
  protected readonly undoProblem = this.session.undoProblem;
  protected readonly markText = markText;

  protected readonly linking = signal(false); // the link panel is open

  protected retry() {
    this.session.retry();
  }

  protected openLink() {
    this.session.clearMessages();
    this.linking.set(true);
  }

  protected closeLink() {
    this.linking.set(false);
    this.session.refocus(this.host.nativeElement, 'link');
  }

  protected linkLabel(): string {
    return 'Link the ' + this.date() + ' row to my account';
  }

  protected linkedNow(e: LinkedEvent) {
    const { svc, notice } = this.session;
    const t = this.row();
    this.linking.set(false);
    this.session.put({ ...t, transfer_link_id: e.linkId, transfer_status: 'confirmed' });
    if (e.other) svc.setTransfer(e.other.id, e.linkId, 'confirmed'); // a no-op when it is not on this page
    this.session.clearMessages();
    this.undoLink.set(e.linkId);
    const to = e.other
      ? `the ${formatIsoDate(e.other.txn_date)} row in ${this.nameOf(e.other.account_id)}`
      : this.nameOf(e.accountId);
    notice.set(
      `Linked the ${formatIsoDate(t.txn_date)} row to ${to}. It is now left out of spending and income totals.`,
    );
    this.session.refocus(this.host.nativeElement, 'mark');
  }

  private nameOf(id: number | null): string {
    return this.accounts.accounts().find((a) => a.id === id)?.name ?? 'Account ' + id;
  }

  protected undoLast() {
    const { svc, data, row, unsaved } = this.session;
    const id = this.undoLink();
    if (id === null) return;
    this.session.clearMessages();
    unsaved.set(null);
    this.transfers.unlink(id).subscribe({
      next: () => {
        const held = svc.items().filter((t) => t.transfer_link_id === id);
        for (const r of held) svc.setTransfer(r.id, null, null);
        row.update((r) =>
          r.transfer_link_id === id ? { ...r, transfer_link_id: null, transfer_status: null } : r,
        );
        data.changed();
        this.session.refocus(this.host.nativeElement, 'link');
        this.session.notice.set('Link removed.');
      },
      error: (e: HttpErrorResponse) => {
        this.session.failed('undo', e, this.undoProblem, () => this.undoLast());
        if (unsaved() === 'undo') this.undoLink.set(id);
        else data.reload();
      },
    });
  }

  // A link to the Transfers page leaves the dialog behind.
  protected leave() {
    this.ref.close();
  }

  protected staleRows() {
    this.session.data.reload();
  }
}
