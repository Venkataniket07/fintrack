import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ScoreFill, strength } from './score-fill';

@Component({
  imports: [ScoreFill],
  template: `<span class="meter"><i [ftScore]="score()"></i></span>`,
})
class Host {
  readonly score = signal(87);
}

describe('strength', () => {
  it('is high from 80, middling from 50 and low below that', () => {
    expect([100, 80, 79, 50, 49, 0].map(strength)).toEqual(['high', 'high', 'mid', 'mid', 'low', 'low']);
  });
});

describe('ScoreFill', () => {
  it('is as long as the score of 100 and carries how strong the score is', () => {
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    const fill = (fixture.nativeElement as HTMLElement).querySelector('i') as HTMLElement;
    expect(fill.style.width).toBe('87%');
    expect(fill.dataset['strength']).toBe('high');

    fixture.componentInstance.score.set(62);
    fixture.detectChanges();
    expect(fill.style.width).toBe('62%');
    expect(fill.dataset['strength']).toBe('mid');

    fixture.componentInstance.score.set(30);
    fixture.detectChanges();
    expect(fill.dataset['strength']).toBe('low');
  });
});
