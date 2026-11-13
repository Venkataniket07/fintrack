import { Dialog } from '@angular/cdk/dialog';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { flat, tick } from '../testing/dialog-helpers';
import { DialogFrame, FRAME_CONFIG } from './dialog-frame';

@Component({
  imports: [DialogFrame],
  template: `<app-dialog-frame title="Add an account"
    ><p class="inside">The form</p></app-dialog-frame
  >`,
})
class Host {}

@Component({
  imports: [DialogFrame],
  template: `<app-dialog-frame title="Wide one" [wide]="true"><p>The form</p></app-dialog-frame>`,
})
class WideHost {}

@Component({
  imports: [DialogFrame],
  template: `<app-dialog-frame title="With a note"
    ><button frameInfo type="button" class="note">i</button><p>The form</p></app-dialog-frame
  >`,
})
class InfoHost {}

describe('DialogFrame', () => {
  let dialogs: Dialog;
  const panel = () => document.querySelector<HTMLElement>('.cdk-dialog-container');

  beforeEach(() => {
    dialogs = TestBed.inject(Dialog);
  });

  afterEach(() => dialogs.closeAll());

  function open(opener?: HTMLElement) {
    const ref = dialogs.open(Host, { ...FRAME_CONFIG, restoreFocus: opener ?? true });
    tick();
    return ref;
  }

  it('puts what is marked frameInfo in the title row beside the title, not in the body', () => {
    dialogs.open(InfoHost, FRAME_CONFIG);
    tick();
    const note = document.querySelector('.note')!;
    expect(note.closest('header')).not.toBeNull();
    expect(note.previousElementSibling?.id).toBe('dialog-frame-title');
    expect(document.querySelector('.body .note')).toBeNull();
  });

  it('names a popup opened over another by its own title, not the first one', () => {
    dialogs.open(Host, FRAME_CONFIG);
    tick();
    dialogs.open(InfoHost, FRAME_CONFIG);
    tick();
    const [first, second] = [...document.querySelectorAll<HTMLElement>('.cdk-dialog-container')];
    const named = (c: HTMLElement) => flat(document.getElementById(c.getAttribute('aria-labelledby') ?? ''));
    expect(named(first)).toBe('Add an account');
    expect(named(second)).toBe('With a note');
    expect(second.contains(document.getElementById(second.getAttribute('aria-labelledby') ?? ''))).toBe(true);
  });

  it('tells assistive technology the popup is modal, since it blocks the page behind it', () => {
    open();
    expect(document.querySelector('.cdk-dialog-container')?.getAttribute('aria-modal')).toBe('true');
  });

  it('names the dialog by its title and shows what it is given', () => {
    open();
    const title = document.querySelector('#dialog-frame-title');
    expect(flat(title)).toBe('Add an account');
    expect(panel()?.getAttribute('role')).toBe('dialog');
    expect(panel()?.getAttribute('aria-labelledby')).toBe('dialog-frame-title');
    expect(flat(document.querySelector('.inside'))).toBe('The form');
  });

  it('closes from its Close button and gives the focus back to the opener', async () => {
    const opener = document.body.appendChild(document.createElement('button'));
    opener.focus();
    open(opener);
    document.querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click();
    tick();
    await new Promise((resolve) => setTimeout(resolve));
    expect(panel()).toBeNull();
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });

  it('is the normal width unless it asks to be wide', () => {
    open();
    const frame = document.querySelector<HTMLElement>('app-dialog-frame')!;
    expect(frame.classList.contains('wide')).toBe(false);
    dialogs.closeAll();
    dialogs.open(WideHost, { ...FRAME_CONFIG });
    tick();
    expect(document.querySelector('app-dialog-frame')?.classList.contains('wide')).toBe(true);
  });

  it('is a bottom sheet on a phone through a class the stylesheet reads', () => {
    open();
    expect(panel()?.closest('.cdk-overlay-pane')?.classList.contains('ft-sheet')).toBe(true);
  });
});
