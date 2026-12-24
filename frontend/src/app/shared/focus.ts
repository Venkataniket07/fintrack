import { Injector, afterNextRender } from '@angular/core';

// For an action whose own button goes away or turns off: once the page has redrawn, focus moves to what took its place
// instead of falling to the body. `onlyIfLost` leaves a focus that survived where it is.
export function focusNext(
  host: HTMLElement,
  injector: Injector,
  selector: string,
  onlyIfLost = false,
) {
  afterNextRender(
    () => {
      const here = document.activeElement;
      if (onlyIfLost && here && here !== document.body) return;
      host.querySelector<HTMLElement>(selector)?.focus();
    },
    { injector },
  );
}
