import { Dialog } from '@angular/cdk/dialog';
import type { SettingsArea, SettingsData } from '../pages/settings/settings-dialog';
import { FRAME_CONFIG } from './dialog-frame';

// The popup loads when first wanted. Focus goes back to `opener` when it closes.
export async function openSettings(dialog: Dialog, area: SettingsArea, opener: HTMLElement | undefined) {
  const { SettingsDialog } = await import('../pages/settings/settings-dialog');
  const data: SettingsData = { area };
  dialog.open(SettingsDialog, { ...FRAME_CONFIG, data, restoreFocus: opener ?? true });
}
