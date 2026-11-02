import { ChangeDetectionStrategy, Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

@Component({
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `@if (shown()) {
    <p animate.leave="leaving">A card</p>
  }`,
})
class Host {
  readonly shown = signal(true);
}

// jsdom runs no CSS animations. A card that leaves with animate.leave must still be gone when a spec
// looks for it, or every spec that expects "gone after the answer" would need a wait.
describe('animate.leave in the specs', () => {
  it('removes the element at once because no animation runs', async () => {
    const fixture = TestBed.createComponent(Host);
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('p')).not.toBeNull();

    fixture.componentInstance.shown.set(false);
    await fixture.whenStable();

    expect(fixture.nativeElement.querySelector('p')).toBeNull();
  });
});
