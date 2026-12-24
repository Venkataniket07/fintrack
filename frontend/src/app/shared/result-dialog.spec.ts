import { Dialog } from '@angular/cdk/dialog';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { buttonIn, flat, tick } from '../testing/dialog-helpers';
import { ResultService } from './result-dialog';

describe('ResultService', () => {
  let results: ResultService;
  const box = () => document.querySelector<HTMLElement>('app-result-dialog');
  const container = () => document.querySelector<HTMLElement>('.cdk-dialog-container');

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: 'transfers', children: [] }])],
    });
    results = TestBed.inject(ResultService);
  });

  afterEach(() => TestBed.inject(Dialog).closeAll());

  it('answers in an alert dialog that says what was found, with no spinner', () => {
    results.show({
      found: true,
      title: 'Found 2 possible transfers',
      body: 'Both are under Suggested.',
      goTo: { label: 'Show them', path: '/transfers' },
    });
    tick();
    expect(container()?.getAttribute('role')).toBe('alertdialog');
    expect(flat(box()!.querySelector('h2'))).toBe('Found 2 possible transfers');
    expect(flat(box())).toContain('Both are under Suggested.');
    expect(box()!.querySelector('[role="progressbar"], .spinner')).toBeNull();
    expect(container()?.getAttribute('aria-labelledby')).toBe(box()!.querySelector('h2')!.id);
    expect(container()?.getAttribute('aria-describedby')).toBe(box()!.querySelector('p')!.id);
  });

  it('goes to the page from "Show them" and closes', async () => {
    results.show({
      found: true,
      title: 'Found 2',
      body: 'b',
      goTo: { label: 'Show them', path: '/transfers' },
    });
    tick();
    buttonIn(box()!, 'Show them')!.click();
    tick();
    await new Promise((resolve) => setTimeout(resolve));
    expect(TestBed.inject(Router).url).toBe('/transfers');
    expect(box()).toBeNull();
  });

  it('offers only Close when there is nothing to show', () => {
    results.show({ found: false, title: 'No new transfers found', body: 'Checked 142 rows.' });
    tick();
    expect([...box()!.querySelectorAll('button')].map((b) => b.textContent?.trim())).toEqual([
      'Close',
    ]);
  });

  it('keeps Close beside "Show them" and puts "Show them" first', () => {
    results.show({
      found: true,
      title: 't',
      body: 'b',
      goTo: { label: 'Show them', path: '/transfers' },
    });
    tick();
    expect([...box()!.querySelectorAll('button')].map((b) => b.textContent?.trim())).toEqual([
      'Show them',
      'Close',
    ]);
  });

  it('offers an undo beside the other actions, and shows the steps when given them', async () => {
    results.show({
      found: true,
      title: 't',
      body: 'b',
      steps: { names: ['Choose', 'Check', 'Confirm'], current: 2 },
      goTo: { label: 'Show them', path: '/transfers' },
      undo: { label: 'Undo import', path: '/transfers?undo=1' },
    });
    tick();
    expect(box()!.querySelector('[aria-current="step"]')?.textContent?.trim()).toBe('Confirm');
    expect([...box()!.querySelectorAll('button')].map((b) => b.textContent?.trim())).toEqual([
      'Show them',
      'Undo import',
      'Close',
    ]);
    buttonIn(box()!, 'Undo import')!.click();
    tick();
    await new Promise((resolve) => setTimeout(resolve));
    expect(TestBed.inject(Router).url).toBe('/transfers?undo=1');
  });

  it('says in words, not only in its icon, whether something was found', () => {
    results.show({ found: false, title: 'No new repeats found', body: 'b' });
    tick();
    expect(box()!.querySelector('.icon')?.getAttribute('aria-hidden')).toBe('true');
    expect(flat(box()!.querySelector('h2'))).toContain('No new repeats found');
  });
});
