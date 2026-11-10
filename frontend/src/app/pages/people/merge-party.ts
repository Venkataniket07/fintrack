import { DIALOG_DATA, Dialog, DialogRef } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { Party } from '../../models/party';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { MergeReview, MergeReviewData } from './merge-review';

export interface MergePartyData {
  party: Party;
  candidates: Party[]; // the parties it may be merged into
  noTarget: string; // what to say when there are none
  kindLabel: (kind: Party['kind']) => string;
  opener?: HTMLElement; // gets focus back when the review closes
}

// Choose the party to merge into; the review of both sides follows, and nothing is merged until it is confirmed there.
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
            <select id="merge-into" data-search="on" [value]="target()" (change)="pick($event)">
              <option value="" [selected]="!target()">
                Choose a {{ party.kind === 'person' ? 'person' : 'party' }}…
              </option>
              @for (c of candidates; track c.id) {
                <option [value]="c.id" [selected]="'' + c.id === target()">
                  {{ c.name }} ({{ data.kindLabel(c.kind) }}, {{ c.count }}
                  {{ c.count === 1 ? 'row' : 'rows' }})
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
                <li>
                  Future imports of {{ party.name }}’s VPAs, account numbers and names land on
                  {{ into.name }}.
                </li>
                <li>You see both sides first, and can undo it right after.</li>
              </ul>
            </div>
          }
          <div class="actions">
            <button type="submit" class="primary" [disabled]="!chosen()">Review merge</button>
            <button type="button" class="quiet" (click)="ref.close()">Cancel</button>
          </div>
        </form>
      }
    </div>
  `,
})
export class MergeParty {
  private readonly dialog = inject(Dialog);
  protected readonly ref = inject<DialogRef<boolean>>(DialogRef);
  protected readonly data = inject<MergePartyData>(DIALOG_DATA);
  protected readonly party = this.data.party;
  protected readonly candidates = this.data.candidates;

  protected readonly target = signal('');
  protected readonly chosen = computed(
    () => this.candidates.find((c) => '' + c.id === this.target()) ?? null,
  );

  protected pick(e: Event) {
    this.target.set((e.target as HTMLSelectElement).value);
  }

  protected submit(e: Event) {
    e.preventDefault();
    const into = this.chosen();
    if (!into) return;
    const review: MergeReviewData = {
      source: this.party,
      target: into,
      title: `Merge “${this.party.name}” into “${into.name}”`,
      why: 'You chose this merge.',
      kindLabel: this.data.kindLabel,
    };
    this.ref.close(false);
    this.dialog.open(MergeReview, {
      ...FRAME_CONFIG,
      autoFocus: 'dialog',
      data: review,
      restoreFocus: this.data.opener ?? true,
    });
  }
}
