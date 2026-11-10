import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { EmptyState } from './empty-state';

@Component({
  imports: [EmptyState],
  template: `<app-empty-state
    heading="No transactions yet"
    [message]="message()"
    [icon]="icon()"
    [actionLabel]="label()"
    [actionLink]="link()"
    [secondary]="secondary()"
    (action)="clicks.set(clicks() + 1)"
  />`,
})
class Host {
  readonly message = signal<string | undefined>('Import a statement to see them here.');
  readonly icon = signal<'transactions' | undefined>('transactions');
  readonly label = signal<string | undefined>('Go to Import');
  readonly link = signal<string | undefined>('/imports');
  readonly secondary = signal(false);
  readonly clicks = signal(0);
}

describe('EmptyState', () => {
  function show() {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    return { fixture, root, host: fixture.componentInstance };
  }

  it('shows the heading, the message and an icon', () => {
    const { root } = show();
    expect(root.querySelector('h2')?.textContent).toBe('No transactions yet');
    expect(root.querySelector('p')?.textContent).toBe('Import a statement to see them here.');
    expect(root.querySelector('app-icon svg')).not.toBeNull();
  });

  it('offers a link when it has a route', () => {
    const { root } = show();
    const link = root.querySelector('a');
    expect(link?.textContent).toBe('Go to Import');
    expect(link?.getAttribute('href')).toBe('/imports');
    expect(root.querySelector('button')).toBeNull();
  });

  it('offers a button that emits when it has no route', () => {
    const { fixture, root, host } = show();
    host.link.set(undefined);
    fixture.detectChanges();
    expect(root.querySelector('a')).toBeNull();
    root.querySelector('button')!.click();
    expect(host.clicks()).toBe(1);
  });

  it('leaves out the icon, the message and the action when not given', () => {
    const { fixture, root, host } = show();
    host.icon.set(undefined);
    host.message.set(undefined);
    host.label.set(undefined);
    fixture.detectChanges();
    expect(root.querySelector('h2')?.textContent).toBe('No transactions yet');
    expect(root.querySelector('app-icon')).toBeNull();
    expect(root.querySelector('p')).toBeNull();
    expect(root.querySelector('a, button')).toBeNull();
  });

  it('shows its action as the primary button unless it is marked secondary', () => {
    const { fixture, root, host } = show();
    host.link.set(undefined);
    fixture.detectChanges();
    expect(root.querySelector('button')?.classList.contains('secondary')).toBe(false);
    host.secondary.set(true);
    fixture.detectChanges();
    expect(root.querySelector('button')?.classList.contains('secondary')).toBe(true);
  });
});
