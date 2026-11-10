import { Directive, input } from '@angular/core';

export type Strength = 'high' | 'mid' | 'low';

export function strength(score: number): Strength {
  return score >= 80 ? 'high' : score >= 50 ? 'mid' : 'low';
}

// The filled part of a score bar: as long as the score of 100, and tagged with how strong the score is so the
// stylesheet can colour it (green, orange, grey) without the template knowing the colours.
@Directive({
  selector: 'i[ftScore]',
  host: { '[style.width.%]': 'ftScore()', '[attr.data-strength]': 'strength()' },
})
export class ScoreFill {
  readonly ftScore = input.required<number>();

  protected strength(): Strength {
    return strength(this.ftScore());
  }
}
