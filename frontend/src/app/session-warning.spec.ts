import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { LiveAnnouncer } from '@angular/cdk/a11y';
import { Dialog, DialogRef } from '@angular/cdk/dialog';
import { ApplicationRef, Component } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AuthService } from './auth.service';
import { SessionClock } from './session-clock';
import { SESSION_CHANNEL } from './session-sync';
import { SessionWarning } from './session-warning';
import { FRAME_CONFIG } from './shared/dialog-frame';
import { FakeSessionChannel } from './testing/session-channel';

describe('SessionWarning', () => {
  let http: HttpTestingController;
  let auth: AuthService;
  let clock: SessionClock;
  let channel: FakeSessionChannel;
  let fixture: ComponentFixture<SessionWarning>;
  let logoutNow: number;
  let expired: number;

  const status = (idle: number, total: number) => ({
    password_set: true,
    logged_in: true,
    idle_seconds_left: idle,
    session_seconds_left: total,
    idle_limit_seconds: 1800,
  });
  const root = () => fixture.nativeElement as HTMLElement;
  const box = () => root().querySelector('[role="alertdialog"]');
  const text = (sel: string) => root().querySelector(sel)?.textContent?.trim();
  const buttons = () => [...root().querySelectorAll('button')].map((b) => b.textContent?.trim());
  const click = (label: string) =>
    [...root().querySelectorAll('button')].find((b) => b.textContent?.trim() === label)?.click();
  const spoken = () => text('[aria-live]') ?? '';
  // A second at a time, as the page's own count does, so every step is seen.
  const pass = (seconds: number) => {
    for (let i = 0; i < seconds; i++) {
      vi.advanceTimersByTime(1000);
      fixture.detectChanges();
    }
  };
  const begin = (idle: number, total = 40000) => {
    auth.status.set(status(idle, total));
    clock.learn(status(idle, total));
    fixture.detectChanges();
  };

  beforeEach(() => {
    vi.useFakeTimers();
    channel = new FakeSessionChannel();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: SESSION_CHANNEL, useValue: channel },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    auth = TestBed.inject(AuthService);
    clock = TestBed.inject(SessionClock);
    fixture = TestBed.createComponent(SessionWarning);
    logoutNow = expired = 0;
    fixture.componentInstance.logoutNow.subscribe(() => logoutNow++);
    fixture.componentInstance.expired.subscribe(() => expired++);
  });

  afterEach(() => {
    fixture.destroy();
    http.verify();
    vi.useRealTimers();
  });

  describe('with a short idle limit', () => {
    // A request restarts the count a minute short (the server writes activity once a minute), so a limit of
    // two minutes shows 1:00 right after one. Warning at two minutes would then never go away.
    const short = (limit: number, idle: number) => {
      const s = { ...status(idle, 40000), idle_limit_seconds: limit };
      auth.status.set(s);
      clock.learn(s);
      fixture.detectChanges();
    };

    it('does not warn right after a request at a two-minute limit, but when half the visible time is gone', () => {
      short(120, 120);
      clock.touch(); // 60 s visible
      pass(1);
      expect(box()).toBeNull();
      pass(28); // 31 s left
      expect(box()).toBeNull();
      pass(2); // 29 s left
      expect(text('h3')).toBe('Still there?');
    });

    it('says the time that is really left when the warning opens, not a minute it is short of', () => {
      short(120, 120);
      clock.touch(); // 60 s visible
      pass(31); // the warning opened at 30 s
      expect(spoken()).toBe('You will be logged out in 30 seconds.');
    });

    it('warns a minute before at a three-minute limit', () => {
      short(180, 180);
      clock.touch(); // 120 s visible
      pass(59);
      expect(box()).toBeNull();
      pass(2);
      expect(text('.left')).toBe('0:59');
    });

    it('keeps the two minutes for a limit of five minutes or more', () => {
      short(300, 300);
      clock.touch(); // 240 s visible
      pass(119); // 121 s left
      expect(box()).toBeNull();
      pass(2); // 119 s left
      expect(text('h3')).toBe('Still there?');
    });
  });

  describe('before the idle logout', () => {
    it('says nothing while there is plenty of time', () => {
      begin(1500);
      pass(60);
      expect(box()).toBeNull();
      expect(spoken()).toBe('');
    });

    it('asks "Still there?" two minutes before, with the time left and two choices', () => {
      begin(125);
      pass(4);
      expect(box()).toBeNull();
      pass(1);
      expect(text('h3')).toBe('Still there?');
      expect(text('.left')).toBe('2:00');
      expect(buttons()).toEqual(['Stay logged in', 'Log out now']);
      pass(5);
      expect(text('.left')).toBe('1:55');
    });

    it('does not promise a logout in 0:00: at zero it says the session may have ended, and Stay logged in checks', () => {
      begin(125);
      pass(125);
      expect(text('p')).toBe('Your session may have ended. Press Stay logged in to check.');
      expect(root().querySelector('.left')).toBeNull();
      expect(spoken()).toBe('Your session may have ended. Press Stay logged in to check.');
      expect(buttons()).toEqual(['Stay logged in', 'Log out now']);
    });

    it('keeps the count out of the reading order and speaks only at 2:00, 1:00 and 0:10', () => {
      begin(130);
      expect(root().querySelector('.left')).toBeNull();
      pass(10);
      expect(root().querySelector('.left')?.getAttribute('aria-hidden')).toBe('true');
      expect(spoken()).toBe('You will be logged out in 2 minutes.');
      pass(30); // 1:30 left
      expect(spoken()).toBe('You will be logged out in 2 minutes.');
      pass(30); // 1:00
      expect(spoken()).toBe('You will be logged out in 1 minute.');
      pass(30); // 0:30
      expect(spoken()).toBe('You will be logged out in 1 minute.');
      pass(20); // 0:10
      expect(spoken()).toBe('You will be logged out in 10 seconds.');
    });

    it('puts focus on Stay logged in, and gives it back when the warning goes', () => {
      const before = document.createElement('button');
      document.body.append(before);
      before.focus();
      begin(130);
      pass(10);
      TestBed.tick(); // the focus moves after the page has been drawn
      expect(document.activeElement?.textContent?.trim()).toBe('Stay logged in');
      auth.heardActive();
      pass(1);
      expect(box()).toBeNull();
      expect(document.activeElement).toBe(before);
      before.remove();
    });

    it('leaves focus in an open dialog, and does not pull it back when the warning goes', () => {
      const dialog = TestBed.inject(Dialog);
      @Component({ template: '<button id="in-dialog">Inside</button>' })
      class Inner {}
      const ref = dialog.open(Inner);
      TestBed.inject(ApplicationRef).tick();
      const inside = document.getElementById('in-dialog')!;
      inside.focus();
      begin(130);
      pass(10);
      TestBed.tick();
      expect(box()).not.toBeNull();
      expect(document.activeElement).toBe(inside);
      expect(spoken()).toBe('You will be logged out in 2 minutes.');
      auth.heardActive();
      pass(1);
      expect(box()).toBeNull();
      expect(document.activeElement).toBe(inside);
      ref.close();
    });

    describe('while a modal dialog is open', () => {
      @Component({ template: '<button id="in-dialog">Inside</button>' })
      class Inner {}
      let announce: ReturnType<typeof vi.spyOn>;
      let ref: DialogRef<unknown, Inner>;

      beforeEach(() => {
        announce = vi.spyOn(TestBed.inject(LiveAnnouncer), 'announce').mockResolvedValue();
        ref = TestBed.inject(Dialog).open(Inner, FRAME_CONFIG);
        TestBed.inject(ApplicationRef).tick();
        document.getElementById('in-dialog')!.focus();
      });
      afterEach(() => ref.close());

      // The CDK hides the whole page from a screen reader while a dialog is open, the warning's own live region
      // with it; the announcer's element is kept outside that, so it is what is heard.
      it('is said through the announcer, because the page and its live region are hidden', () => {
        begin(130);
        pass(10);
        expect(root().getAttribute('aria-hidden')).toBe('true');
        expect(announce).toHaveBeenCalledWith(
          'You will be logged out in 2 minutes. Close this dialog first.',
          'polite',
        );
        pass(60); // 1:00 left
        expect(announce).toHaveBeenCalledTimes(2);
      });

      it('clears the announcer when the warning goes, so its last line cannot be read later', () => {
        const clear = vi.spyOn(TestBed.inject(LiveAnnouncer), 'clear');
        begin(130);
        pass(10);
        expect(clear).not.toHaveBeenCalled();
        auth.heardActive();
        pass(1);
        expect(box()).toBeNull();
        expect(clear).toHaveBeenCalled();
      });

      it('takes focus once the dialog is closed and the warning is still up', () => {
        begin(130);
        pass(10);
        TestBed.tick();
        expect(document.activeElement?.id).toBe('in-dialog');
        ref.close();
        TestBed.inject(ApplicationRef).tick();
        fixture.detectChanges();
        TestBed.tick();
        expect(document.activeElement?.textContent?.trim()).toBe('Stay logged in');
      });
    });

    it('is not sent to the announcer when no dialog hides the page; the page itself says it', () => {
      const announce = vi.spyOn(TestBed.inject(LiveAnnouncer), 'announce').mockResolvedValue();
      begin(130);
      pass(10);
      expect(spoken()).toBe('You will be logged out in 2 minutes.');
      expect(announce).not.toHaveBeenCalled();
    });

    it('leaves focus in the transaction details, which keep it as the dialog does', () => {
      const pane = document.createElement('aside');
      pane.setAttribute('data-focus-owner', '');
      const field = document.createElement('input');
      pane.append(field);
      document.body.append(pane);
      field.focus();
      begin(130);
      pass(10);
      TestBed.tick();
      expect(box()).not.toBeNull();
      expect(document.activeElement).toBe(field);
      pane.remove();
    });

    it('does not take focus back from a person who moved on while it was up', () => {
      const before = document.createElement('button');
      const elsewhere = document.createElement('button');
      document.body.append(before, elsewhere);
      before.focus();
      begin(130);
      pass(10);
      TestBed.tick();
      expect(document.activeElement?.textContent?.trim()).toBe('Stay logged in');
      elsewhere.focus();
      auth.heardActive();
      pass(1);
      expect(document.activeElement).toBe(elsewhere);
      before.remove();
      elsewhere.remove();
    });

    it('makes one request on Stay logged in, then clears the warning and tells the other tabs', () => {
      begin(125);
      pass(5);
      click('Stay logged in');
      click('Stay logged in'); // a second press while the first is out
      const req = http.expectOne('/api/auth/status');
      req.flush(status(1800, 39000));
      pass(1);
      expect(box()).toBeNull();
      expect(channel.sent).toEqual(['active']);
      expect(expired).toBe(0);
    });

    it('goes to the login if the server had already ended the session', () => {
      begin(125);
      pass(5);
      click('Stay logged in');
      http.expectOne('/api/auth/status').flush({ password_set: true, logged_in: false });
      expect(expired).toBe(1);
    });

    it('keeps the warning when the server cannot be reached, and lets the person press again', () => {
      begin(125);
      pass(5);
      click('Stay logged in');
      http.expectOne('/api/auth/status').error(new ProgressEvent('error'));
      pass(1);
      expect(box()).not.toBeNull();
      click('Stay logged in');
      http.expectOne('/api/auth/status').flush(status(1800, 39000));
    });

    it('hands "Log out now" to the shell', () => {
      begin(125);
      pass(5);
      click('Log out now');
      expect(logoutNow).toBe(1);
    });

    it('goes away when another tab reports activity, and when the session ends', () => {
      begin(125);
      pass(5);
      auth.heardActive();
      pass(1);
      expect(box()).toBeNull();
      begin(100);
      pass(1);
      expect(box()).not.toBeNull();
      auth.expire();
      pass(1);
      expect(box()).toBeNull();
    });

    it('never asks the server by itself, however long it waits', () => {
      begin(125);
      pass(180);
      expect(text('p')).toContain('may have ended');
      http.expectNone(() => true);
    });
  });

  describe('before the 12-hour limit', () => {
    it('says "Save your work" ten minutes before, and it can be put away', () => {
      begin(1800, 605);
      pass(4);
      expect(box()).toBeNull();
      pass(1);
      expect(text('h3')).toBe('Save your work');
      expect(text('.left')).toBe('10:00');
      expect(buttons()).toEqual(['OK']);
      expect(spoken()).toBe(
        'Your session reaches its time limit in 10 minutes. Save your work.',
      );
      click('OK');
      pass(1);
      expect(box()).toBeNull();
      pass(60);
      expect(box()).toBeNull();
    });

    it('does not offer to stay, because staying does not move the 12 hours', () => {
      begin(1800, 300);
      pass(1);
      expect(buttons()).not.toContain('Stay logged in');
    });

    it('gives way to the idle warning when that comes first', () => {
      begin(100, 500);
      pass(1);
      expect(text('h3')).toBe('Still there?');
    });

    it('gives the session notice when the 12 hours come before the idle time runs out', () => {
      begin(100, 90);
      pass(1);
      expect(text('h3')).toBe('Save your work');
    });
  });

  it('shows nothing to a person who is logged out', () => {
    fixture.detectChanges();
    pass(10);
    expect(box()).toBeNull();
  });
});
