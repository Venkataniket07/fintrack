import { Dialog } from '@angular/cdk/dialog';
import { EnvironmentInjector, Injectable, inject } from '@angular/core';
import { catchError, forkJoin, of } from 'rxjs';
import { ImportsService } from '../imports.service';
import type { ImportData } from '../pages/imports/import-dialog';
import { STEPS_UNFINISHED, importSummary } from '../pages/imports/import-summary';
import { NO_FILTER, TransactionsService } from '../transactions.service';
import { WaitingService } from '../waiting.service';
import { FRAME_CONFIG } from './dialog-frame';
import { loadOrTell } from './lazy-load';
import { ResultService } from './result-dialog';
import { Snackbar } from './snackbar';

// The Import a statement popup, from wherever the button is. It loads when first wanted. When statements went in, the
// page behind reads again and a popup says what was added and what needs a look.
@Injectable({ providedIn: 'root' })
export class ImportLauncher {
  private readonly injector = inject(EnvironmentInjector);

  // `account` is the account the button belongs to. Focus goes back to `opener` (by default the button that was
  // pressed) when the popup closes.
  async open(opener?: HTMLElement | null, account: number | null = null) {
    const back =
      opener ??
      (document.activeElement instanceof HTMLElement ? document.activeElement : undefined);
    const loaded = await loadOrTell(() => import('../pages/imports/import-dialog'), this.injector.get(Snackbar));
    if (!loaded) return;
    const { ImportDialog } = loaded;
    const data: ImportData = { account, done: [], saving: 0 };
    // Closing the popup does not stop a file that is being saved, so the page and the summary wait for it.
    data.late = (problem) => {
      if (problem) this.injector.get(Snackbar).show(problem);
      if (data.saving === 0) this.after(data);
    };
    const ref = this.injector
      .get(Dialog)
      .open(ImportDialog, { ...FRAME_CONFIG, data, restoreFocus: back ?? true });
    ref.closed.subscribe(() => {
      if (data.saving === 0) this.after(data);
    });
  }

  private after(data: ImportData) {
    if (!data.done.length) return;
    this.injector.get(ImportsService).imported();
    this.injector.get(WaitingService).load(); // new rows can bring new suggestions
    this.whenStepsEnd(
      data.done.filter((d) => d.result.steps === 'running').map((d) => d.result.import_id),
    );
    const rows = this.injector.get(TransactionsService);
    // Rows in the statements' days that still need a look: the question the popup answers with a count.
    const asks = data.done.map((d) =>
      rows
        .count({
          ...NO_FILTER,
          kind: 'review',
          account_id: d.result.account_id,
          date_from: d.from,
          date_to: d.to,
        })
        .pipe(catchError(() => of(0))),
    );
    forkJoin(asks).subscribe((counts) => {
      const review = counts.reduce((a, b) => a + b, 0);
      this.injector.get(ResultService).show(importSummary(data.done, review));
    });
  }

  // The payees and suggestions are made after the import, in the background: when they are ready the pages read again,
  // and the user is told if a step did not finish.
  private whenStepsEnd(importIds: number[]) {
    if (!importIds.length) return;
    const api = this.injector.get(ImportsService);
    forkJoin(importIds.map((id) => api.afterSteps(id))).subscribe((ended) => {
      api.imported();
      this.injector.get(WaitingService).load();
      if (ended.includes('failed')) this.injector.get(Snackbar).show(STEPS_UNFINISHED);
    });
  }
}
