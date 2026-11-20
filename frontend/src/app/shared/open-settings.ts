import { Dialog } from '@angular/cdk/dialog';
import type { SettingsArea, SettingsData } from '../pages/settings/settings-dialog';
import { FRAME_CONFIG } from './dialog-frame';
import { loadOrTell } from './lazy-load';
import { Snackbar } from './snackbar';

// The popup loads when first wanted. Focus goes back to `opener` when it closes.
export async function openSettings(
  dialog: Dialog,
  bar: Snackbar,
  area: SettingsArea,
  opener: HTMLElement | undefined,
) {
  const loaded = await loadOrTell(() => import('../pages/settings/settings-dialog'), bar);
  if (!loaded) return;
  const { SettingsDialog } = loaded;
  const data: SettingsData = { area };
  dialog.open(SettingsDialog, { ...FRAME_CONFIG, data, restoreFocus: opener ?? true });
}
