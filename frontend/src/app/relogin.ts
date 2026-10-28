import { Dialog, DialogRef } from '@angular/cdk/dialog';
import { Injectable, inject } from '@angular/core';
import { Observable, ReplaySubject, take } from 'rxjs';
import { ReloginDialog } from './relogin-dialog';

// The login box that opens over the page when the session ended under it. The answer is true once the person has
// logged in again, false when they chose the login page instead (or something else ended the session).
@Injectable({ providedIn: 'root' })
export class ReloginService {
  private readonly dialog = inject(Dialog);
  private ref: DialogRef<boolean> | null = null;
  private answer: ReplaySubject<boolean> | null = null;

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
        disableClose: true, // answered with a button; Escape must not drop the reads waiting behind it
      });
      this.ref.closed.subscribe((ok) => {
        this.ref = null;
        this.answer = null;
        answer.next(ok === true);
        answer.complete();
      });
    }
    return this.answer.pipe(take(1));
  }

  dismiss() {
    this.ref?.close(false);
  }
}
