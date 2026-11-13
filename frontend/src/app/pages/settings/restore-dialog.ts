import { ChangeDetectionStrategy, Component } from '@angular/core';
import { DialogFrame } from '../../shared/dialog-frame';

// How a backup is loaded back. It is a command, not a button: loading replaces a database, so it is done on purpose.
@Component({
  selector: 'app-restore-dialog',
  imports: [DialogFrame],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styles: `
    p {
      margin: 0 0 12px;
    }

    pre {
      margin: 0 0 12px;
      padding: 12px 16px;
      overflow-x: auto;
      border: 1px solid var(--ft-border);
      border-radius: 8px;
      background: var(--ft-raised);
    }

    .quiet {
      color: var(--ft-text-2);
    }
  `,
  template: `
    <app-dialog-frame title="Getting the data back">
      <p>
        A backup zip holds a copy of the database and the statement files: unzip it, put
        <code>fintrack.db</code> where the app's database is, and copy the <code>uploads</code> folder back. The JSON
        export is loaded into a new, empty database from the command line:
      </p>
      <pre><code>python -m app.tools.load_export fintrack-export-YYYY-MM-DD.json</code></pre>
      <p>A sealed backup (<code>.ftbackup</code>) is opened into its zip first. It asks for the passphrase:</p>
      <pre><code>python -m app.tools.open_backup fintrack-backup-YYYY-MM-DD.ftbackup</code></pre>
      <p class="quiet">
        Run it from the <code>backend</code> folder. It refuses a database that already has data, and you set the
        password again when you first open the app.
      </p>
    </app-dialog-frame>
  `,
})
export class RestoreDialog {}
