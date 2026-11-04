import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';
import { PersonFit } from '../../models/person';
import { Badge } from '../badge';
import { TxDetailSession } from './tx-detail-session';
import { TxPerson } from './tx-person';

// The people the row's name fits, offered under the fields while the row has no person. Pressing Set is the same
// save as choosing the person from the list, for this row only; nothing is set until then.
@Component({
  selector: 'app-tx-person-suggestion',
  imports: [Badge],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './tx-person-suggestion.scss',
  templateUrl: './tx-person-suggestion.html',
})
export class TxPersonSuggestion {
  readonly person = input.required<TxPerson>();
  private readonly session = inject(TxDetailSession);

  protected readonly fits = computed(() => (this.session.row().person_name ? [] : this.person().fits()));
  protected readonly several = computed(() => this.fits().length > 1);
  protected readonly heading = computed(() => {
    const [only] = this.fits();
    return this.several() ? 'This payee could be one of these people' : `This payee could be ${only?.name}`;
  });

  protected why(f: PersonFit): string {
    const reason = f.matched === 'name' ? 'Same name as the person' : 'Same name as a row already given to them';
    return this.several() ? `${f.name}: ${reason}` : reason;
  }
}
