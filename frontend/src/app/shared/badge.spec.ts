import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Badge, BadgeTone } from './badge';

@Component({
  imports: [Badge],
  template: `<app-badge [tone]="tone()">Uncategorized</app-badge>`,
})
class Host {
  readonly tone = signal<BadgeTone>('expense');
}

describe('Badge', () => {
  it('shows its text and the tone it was given', () => {
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    const badge = (fixture.nativeElement as HTMLElement).querySelector('app-badge')!;
    expect(badge.textContent?.trim()).toBe('Uncategorized');
    expect(badge.getAttribute('data-tone')).toBe('expense');

    fixture.componentInstance.tone.set('cat-rent');
    fixture.detectChanges();
    expect(badge.getAttribute('data-tone')).toBe('cat-rent');
  });
});
