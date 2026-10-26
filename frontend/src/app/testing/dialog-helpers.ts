import { ApplicationRef } from '@angular/core';
import { TestBed } from '@angular/core/testing';

// CDK dialogs render into the overlay container on document.body, not inside a fixture, and are not part of
// any fixture's change detection: run the application's own tick after each step.
export function tick() {
  TestBed.inject(ApplicationRef).tick();
}

export function overlay(): HTMLElement {
  return document.body;
}

// The text of an element with its whitespace collapsed.
export function flat(el: Element | null | undefined): string {
  return el?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
}

// The first button inside `scope` whose text is exactly `label`.
export function buttonIn(scope: ParentNode, label: string): HTMLButtonElement | undefined {
  return [...scope.querySelectorAll('button')].find((b) => b.textContent?.trim() === label);
}

// Set a select's value, or an input's, and tell the component.
export function choose(el: HTMLSelectElement, value: string) {
  el.value = value;
  el.dispatchEvent(new Event('change'));
  tick();
}

export function type(el: HTMLInputElement | HTMLTextAreaElement, value: string) {
  el.value = value;
  el.dispatchEvent(new Event('input'));
  tick();
}
