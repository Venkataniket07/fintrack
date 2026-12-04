import { DestroyRef, inject, signal } from '@angular/core';

// Whether a media query holds, kept up to date; false where the browser cannot say. Call it in an injection context.
export function mediaMatches(query: string) {
  const state = signal(false);
  if (typeof matchMedia !== 'function') return state;
  const list = matchMedia(query);
  state.set(list.matches);
  const on = () => state.set(list.matches);
  list.addEventListener('change', on);
  inject(DestroyRef).onDestroy(() => list.removeEventListener('change', on));
  return state;
}
