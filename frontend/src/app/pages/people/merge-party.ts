import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { Party } from '../../models/party';
import { PartiesService, partyReason } from '../../parties.service';

export interface MergePartyData {
  party: Party;
  candidates: Party[]; // the parties it may be merged into
  noTarget: string; // what to say when there are none
  kindLabel: (kind: Party['kind']) => string;
}

// Merge one party into another: its aliases and rows move, it is removed, and that cannot be undone.
@Component({
  selector: 'app-merge-party',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './party-dialog.scss',
  template: `
    <div class="dialog">
      <h2 id="party-dialog-title">Merge {{ party.name }}</h2>
      @if (candidates.length === 0) {
        <p>{{ data.noTarget }}</p>
        <div class="actions"><button type="button" (click)="ref.close()">Close</button></div>
      } @else {
        <form (submit)="submit($event)" novalidate>
          <div class="field">
            <label for="merge-into">Merge into</label>
            <select id="merge-into" [value]="target()" (change)="pick($event)">
              <option value="" [selected]="!target()">Choose a {{ party.kind === 'person' ? 'person' : 'party' }}…</option>
              @for (c of candidates; track c.id) {
                <option [value]="c.id" [selected]="'' + c.id === target()">
                  {{ c.name }} ({{ data.kindLabel(c.kind) }}, {{ c.count }} {{ c.count === 1 ? 'row' : 'rows' }})
                </option>
              }
            </select>
          </div>
          @if (chosen(); as into) {
            <div class="warn">
              <ul class="moves">
                <li>
                  {{ party.count }} {{ party.count === 1 ? 'row' : 'rows' }} and {{ party.aliases }}
                  {{ party.aliases === 1 ? 'alias' : 'aliases' }} move to {{ into.name }}.
                </li>
                <li>{{ party.name }} is removed. {{ into.name }} keeps its name and type.</li>
                <li>Future imports of {{ party.name }}’s VPAs, account numbers and names land on {{ into.name }}.</li>
                <li><strong>This cannot be undone.</strong></li>
              </ul>
            </div>
          }
          <p class="error" role="alert">{{ error() }}</p>
          <div class="actions">
            <button type="submit" class="primary" [disabled]="busy() || !chosen()">Merge</button>
            <button type="button" (click)="ref.close()">Cancel</button>
          </div>
        </form>
      }
    </div>
  `,
})
export class MergeParty {
  private readonly svc = inject(PartiesService);
  protected readonly ref = inject<DialogRef<boolean>>(DialogRef);
  protected readonly data = inject<MergePartyData>(DIALOG_DATA);
  protected readonly party = this.data.party;
  protected readonly candidates = this.data.candidates;

  protected readonly target = signal('');
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly chosen = computed(() => this.candidates.find((c) => '' + c.id === this.target()) ?? null);

  protected pick(e: Event) {
    this.target.set((e.target as HTMLSelectElement).value);
  }

  protected submit(e: Event) {
    e.preventDefault();
    const into = this.chosen();
    if (this.busy() || !into) return;
    this.busy.set(true);
    this.error.set('');
    this.svc.merge(this.party.id, into.id).subscribe({
      next: () => this.ref.close(true),
      error: (err: HttpErrorResponse) => {
        this.busy.set(false);
        this.error.set(partyReason(err));
      },
    });
  }
}
