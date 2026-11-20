import { Snackbar } from './snackbar';

export const LOAD_FAILED = 'Could not open this window. Reload the page, then try again.';

// A window's code is fetched when first wanted. After the app was rebuilt, or when the connection drops, that fetch can fail,
// so the user is told instead of the button doing nothing.
export async function loadOrTell<T>(load: () => Promise<T>, bar: Snackbar): Promise<T | null> {
  try {
    return await load();
  } catch {
    bar.show(LOAD_FAILED);
    return null;
  }
}
