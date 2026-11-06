import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { Party } from '../../models/party';
import { PartiesService, partyReason } from '../../parties.service';

export interface RenamePartyData {
  party: Party;
}

// A new display name for a party. What the party is matched by (its aliases) does not change.
@Component({
  selector: 'app-rename-party',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './party-dialog.scss',
  template: `
    <div class="dialog">
      <h2 id="party-dialog-title">Rename {{ party.name }}</h2>
      <form (submit)="submit($event)" novalidate>
        <div class="field">
          <label for="party-name">Name</label>
          <input
            id="party-name"
            type="text"
            autocomplete="off"
            maxlength="100"
            [value]="name()"
            [attr.aria-invalid]="error() ? 'true' : null"
            [attr.aria-describedby]="error() ? 'party-name-error' : null"
            (input)="typed($event)"
          />
        </div>
        <p class="sub">Only the name changes. Future imports are still matched by the same VPAs, account numbers and names.</p>
        <p id="party-name-error" class="error" role="alert">{{ error() }}</p>
        <div class="actions">
          <button type="submit" class="primary" [disabled]="busy() || !name().trim()">Save</button>
          <button type="button" class="quiet" (click)="ref.close()">Cancel</button>
        </div>
      </form>
    </div>
  `,
})
export class RenameParty {
  private readonly svc = inject(PartiesService);
  protected readonly ref = inject<DialogRef<boolean>>(DialogRef);
  protected readonly party = inject<RenamePartyData>(DIALOG_DATA).party;

  protected readonly name = signal(this.party.name);
  protected readonly busy = signal(false);
  protected readonly error = signal('');

  protected typed(e: Event) {
    this.name.set((e.target as HTMLInputElement).value);
  }

  protected submit(e: Event) {
    e.preventDefault();
    if (this.busy() || !this.name().trim()) return;
    this.busy.set(true);
    this.error.set('');
    this.svc.rename(this.party.id, this.name()).subscribe({
      next: () => this.ref.close(true),
      error: (err: HttpErrorResponse) => {
        this.busy.set(false);
        this.error.set(partyReason(err));
      },
    });
  }
}
