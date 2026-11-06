import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { Party } from '../../models/party';
import { DialogFrame } from '../../shared/dialog-frame';
import { Money } from '../../shared/money';

export type PartyAction = 'rename' | 'link' | 'matches' | 'merge';

export interface PartyPopupData {
  party: Party;
  kind: string; // the words for its kind, such as Person
}

// What can be done to one row of the lists: a person can be given payees, a payee can only be renamed or merged.
// A choice closes this popup with its name, and the page opens the form for it.
@Component({
  selector: 'app-party-popup',
  imports: [DialogFrame, Money],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    :host {
      display: block;
    }
    .facts {
      display: flex;
      flex-wrap: wrap;
      gap: 4px 16px;
      margin: 0 0 16px;
      color: var(--ft-text-2);
    }
    .acts {
      display: grid;
      gap: 12px;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    li {
      display: grid;
      grid-template-columns: 11rem minmax(0, 1fr);
      align-items: center;
      gap: 4px 16px;
    }
    li button {
      justify-content: center;
    }
    .sub {
      margin: 0;
    }
    @media (max-width: 640px) {
      li {
        grid-template-columns: minmax(0, 1fr);
      }
    }
  `,
  template: `
    <app-dialog-frame [title]="party.name">
      <p class="facts">
        <span>{{ data.kind }}</span>
        <span>{{ party.count }} {{ party.count === 1 ? 'row' : 'rows' }}</span>
        <span>Paid to <app-money [paise]="party.debit_paise" /></span>
        <span>Received <app-money [paise]="party.credit_paise" /></span>
      </p>
      <ul class="acts">
        <li>
          <button type="button" (click)="ref.close('rename')">Rename</button>
          <span class="sub">Change the name shown here and on every row.</span>
        </li>
        @if (party.kind === 'person') {
          <li>
            <button type="button" (click)="ref.close('link')">Link payees</button>
            <span class="sub">Give the rows of payees to this person.</span>
          </li>
          <li>
            <button type="button" (click)="ref.close('matches')">Rows with this name</button>
            <span class="sub"
              >Rows nobody has been given that carry the name. Nothing changes until you link
              them.</span
            >
          </li>
        }
        <li>
          <button type="button" (click)="ref.close('merge')">Merge into another</button>
          <span class="sub"
            >Move everything to one {{ party.kind === 'person' ? 'person' : 'party' }}. You see both
            sides first.</span
          >
        </li>
      </ul>
    </app-dialog-frame>
  `,
})
export class PartyPopup {
  protected readonly data = inject<PartyPopupData>(DIALOG_DATA);
  protected readonly party = this.data.party;
  protected readonly ref = inject<DialogRef<PartyAction>>(DialogRef);
}
