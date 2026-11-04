import { Dialog } from '@angular/cdk/dialog';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { flat, tick } from '../testing/dialog-helpers';
import { INFO, InfoButton, InfoTopic } from './info';

@Component({
  imports: [InfoButton],
  template: `<h1>Transactions</h1>
    <app-info topic="transactions" />`,
})
class Host {}

describe('Info icon', () => {
  let root: HTMLElement;
  const opener = () => root.querySelector<HTMLButtonElement>('button')!;
  const box = () => document.querySelector<HTMLElement>('app-info-dialog');

  beforeEach(() => {
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    root = fixture.nativeElement as HTMLElement;
  });

  afterEach(() => TestBed.inject(Dialog).closeAll());

  it('is a button that says which page it is about and that it opens a dialog', () => {
    expect(opener().getAttribute('aria-label')).toBe('About Transactions');
    expect(opener().getAttribute('aria-haspopup')).toBe('dialog');
  });

  it('opens one plain sentence, "How it works" and "Good to know"', () => {
    opener().click();
    tick();
    expect(flat(box()!.querySelector('h2'))).toBe('About Transactions');
    expect(flat(box()!.querySelector('.lead'))).toBe(INFO.transactions.lead);
    expect([...box()!.querySelectorAll('h3')].map((h) => flat(h))).toEqual([
      'How it works',
      'Good to know',
    ]);
    expect([...box()!.querySelectorAll('ol li')].map((li) => flat(li))).toEqual(
      INFO.transactions.steps,
    );
    expect(flat(box()!.querySelector('.note'))).toBe(INFO.transactions.note);
  });

  it('closes and gives the focus back to the icon', async () => {
    opener().focus();
    opener().click();
    tick();
    document.querySelector<HTMLButtonElement>('button[aria-label="Close"]')!.click();
    tick();
    await new Promise((resolve) => setTimeout(resolve));
    expect(box()).toBeNull();
    expect(document.activeElement).toBe(opener());
  });

  describe('the words', () => {
    const topics = Object.keys(INFO) as InfoTopic[];

    it('cover every page and every card that has the icon', () => {
      expect(topics.sort()).toEqual(
        [
          'accounts',
          'cash',
          'dashboard',
          'own-name',
          'own-payee',
          'people',
          'recurring',
          'settings',
          'transactions',
          'transfers',
          'your-payees',
        ].sort(),
      );
    });

    it.each(topics)('%s: a title, one sentence, two or three steps and a note', (topic) => {
      const i = INFO[topic];
      expect(i.title.startsWith('About ')).toBe(true);
      expect(i.lead.length).toBeGreaterThan(0);
      expect(i.steps.length).toBeGreaterThanOrEqual(2);
      expect(i.steps.length).toBeLessThanOrEqual(3);
      expect(i.note.length).toBeGreaterThan(0);
    });
  });
});
