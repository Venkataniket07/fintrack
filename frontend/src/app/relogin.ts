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
      });
      this.ref.closed.subscribe((ok) => {
        this.ref = null;
        this.answer = null;
        this.refused.set(0);
        // The element focus was to return to may be gone (the warning's button): main is the nearest place.
        const here = document.activeElement;
        if (ok === true && (!here || here === document.body))
          document.getElementById('main')?.focus();
        answer.next(ok === true);
        answer.complete();
      });
    }
    return this.answer.pipe(take(1));
  }

  isOpen(): boolean {
    return this.ref !== null;
  }

  dismiss() {
    this.ref?.close(false);
  }
}
