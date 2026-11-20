import { ChangeDetectionStrategy, Component, inject, input } from '@angular/core';
import { ApiFault } from '../api-fault';

// The words for a list that could not load: the lead sentence, then why when the API said, else to check that it runs.
@Component({
  selector: 'app-load-failure',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `{{ lead() }} {{ fault.hint(retry()) }}`,
})
export class LoadFailure {
  protected readonly fault = inject(ApiFault);
  readonly lead = input.required<string>();
  // False where the sentence is not followed by a Retry button.
  readonly retry = input(true);
}
