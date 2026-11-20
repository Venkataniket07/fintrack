import { TestBed } from '@angular/core/testing';
import { LOAD_FAILED, loadOrTell } from './lazy-load';
import { Snackbar } from './snackbar';

describe('loadOrTell (a window loaded when first wanted)', () => {
  const bar = () => TestBed.inject(Snackbar);

  it('gives what loaded and says nothing', async () => {
    expect(await loadOrTell(() => Promise.resolve({ a: 1 }), bar())).toEqual({ a: 1 });
    expect(bar().current()).toBeNull();
  });

  it('says so in the small note when the file cannot be fetched, as after the app was rebuilt', async () => {
    const failing = () => Promise.reject(new TypeError('Failed to fetch dynamically imported module'));
    expect(await loadOrTell(failing, bar())).toBeNull();
    expect(bar().current()?.text).toBe(LOAD_FAILED);
  });
});
