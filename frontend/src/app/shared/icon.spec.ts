import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Icon } from './icon';

@Component({ imports: [Icon], template: `<app-icon name="transfers" />` })
class Host {}

describe('Icon', () => {
  it('draws an svg that screen readers skip', () => {
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    const el = (fixture.nativeElement as HTMLElement).querySelector('app-icon')!;
    expect(el.getAttribute('aria-hidden')).toBe('true');
    expect(el.querySelector('svg path')?.getAttribute('d')).toContain('M4 8h14');
  });
});
