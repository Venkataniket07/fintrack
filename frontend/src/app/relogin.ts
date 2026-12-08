import { Dialog, DialogRef } from '@angular/cdk/dialog';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, ReplaySubject, take } from 'rxjs';
import { ReloginDialog } from './relogin-dialog';

// The login box that opens over the page when the session ended under it. The answer is true once the person has
// logged in again, false when they chose the login page instead (or something else ended the session).
@Injectable({ providedIn: 'root' })
export class ReloginService {
  private readonly dialog = inject(Dialog);
  private ref: DialogRef<boolean> | null = null;
  private answer: ReplaySubject<boolean> | null = null;
  private readonly refused = signal(0);

  // A change the session refused is not sent again; the box says so, and the page offers its own Retry.
  writeRefused() {
    this.refused.update((n) => n + 1);
  }

  // Reads that fail together share one box and hear the same answer.
  ask(): Observable<boolean> {
    if (!this.answer) {
      const answer = new ReplaySubject<boolean>(1);
      this.answer = answer;
      this.ref = this.dialog.open<boolean>(ReloginDialog, {
        panelClass: 'ft-dialog',
        backdropClass: 'ft-dialog-backdrop',
        ariaLabelledBy: 'relogin-title',
        autoFocus: '#relogin-password',
        data: { writesRefused: this.refused.asReadonly() },
        disableClose: true, // answered with a button; Escape must not drop the reads waiting behind it
        closeOnNavigation: false, // Back must not drop the box while the session is held and the page is still on screen
        ariaModal: true, // the CDK default is false, and a dialog left under this one must not be readable
      });
      this.ref.closed.subscribe((ok) => {
        this.ref = null;
        this.answer = null;
        this.refused.set(0);
        if (ok === true) this.settleFocus();
        answer.next(ok === true);
        answer.complete();
      });
    }
    return this.answer.pipe(take(1));
  }

  // The box gives focus back to the element it came from. When that element is gone or never had focus, the
  // nearest place is whatever still holds the person: a dialog left open (main behind its backdrop would let
  // focus out of it), the transaction details, and only then the page.
  private settleFocus() {
    const here = document.activeElement;
    if (here && here !== document.body) return;
    const dialogs = this.dialog.openDialogs;
    const under =
      dialogs[dialogs.length - 1]?.overlayRef.overlayElement.querySelector<HTMLElement>(
        '.cdk-dialog-container',
      );
    const owner = document.querySelector<HTMLElement>('[data-focus-owner] [tabindex="-1"]');
    (under ?? owner ?? document.getElementById('main'))?.focus();
  }

  isOpen(): boolean {
    return this.ref !== null;
  }

  dismiss() {
    this.ref?.close(false);
  }
}
