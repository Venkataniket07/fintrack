import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Snackbar, SnackbarHost } from './snackbar';

@Component({ imports: [SnackbarHost], template: `<app-snackbar />` })
class Host {}

describe('Snackbar', () => {
  let bar: Snackbar;
  let root: HTMLElement;
  let show: () => void;
  const text = () =>
    root.querySelector('[role="status"]')?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
  const undo = () =>
    [...root.querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Undo');

  beforeEach(() => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(Host);
    root = fixture.nativeElement as HTMLElement;
    bar = TestBed.inject(Snackbar);
    fixture.detectChanges();
    show = () => {
      TestBed.tick();
      fixture.detectChanges();
    };
  });

  afterEach(() => vi.useRealTimers());

  it('is an empty status region until something is said', () => {
    expect(root.querySelector('[role="status"]')).not.toBeNull();
    expect(text()).toBe('');
  });

  it('says what was saved, with no Undo when nothing can be undone', () => {
    bar.show('Account saved');
    show();
    expect(text()).toBe('Account saved');
    expect(undo()).toBeUndefined();
  });

  it('runs the undo once, then says it is undone', () => {
    const run = vi.fn();
    bar.show('Linked 3 rows', { run, done: 'Link undone' });
    show();
    undo()!.click();
    show();
    expect(run).toHaveBeenCalledTimes(1);
    expect(text()).toBe('Link undone');
    expect(undo()).toBeUndefined();
  });

  it('goes away by itself after six seconds', () => {
    bar.show('Account saved');
    show();
    vi.advanceTimersByTime(5_900);
    show();
    expect(text()).toBe('Account saved');
    vi.advanceTimersByTime(200);
    show();
    expect(text()).toBe('');
  });

  it('puts the words on the page again when the same message comes while it is still up', () => {
    bar.show('Account saved');
    show();
    const first = root.querySelector('[role="status"] span');
    bar.show('Account saved');
    show();
    const second = root.querySelector('[role="status"] span');
    expect(text()).toBe('Account saved');
    expect(second).not.toBe(first);
  });

  it('a newer message replaces the older and starts the six seconds again', () => {
    bar.show('First');
    vi.advanceTimersByTime(4_000);
    bar.show('Second');
    vi.advanceTimersByTime(4_000);
    show();
    expect(text()).toBe('Second');
    vi.advanceTimersByTime(2_100);
    show();
    expect(text()).toBe('');
  });
});
