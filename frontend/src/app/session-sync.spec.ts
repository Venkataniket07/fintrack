import { TestBed } from '@angular/core/testing';
import { SESSION_CHANNEL, SessionEvent, SessionSync } from './session-sync';
import { FakeSessionChannel } from './testing/session-channel';

describe('SessionSync', () => {
  let channel: FakeSessionChannel;
  let sync: SessionSync;

  beforeEach(() => {
    channel = new FakeSessionChannel();
    TestBed.configureTestingModule({
      providers: [{ provide: SESSION_CHANNEL, useValue: channel }],
    });
    sync = TestBed.inject(SessionSync);
  });

  it('tells the other tabs a login or a logout, and nothing else', () => {
    sync.announce('login');
    sync.announce('logout');
    sync.announce('active');
    expect(channel.sent).toEqual(['login', 'logout', 'active']);
  });

  it('passes on what another tab announces', () => {
    const heard: SessionEvent[] = [];
    sync.listen((e) => heard.push(e));
    channel.receive('logout');
    channel.receive('login');
    channel.receive('active');
    expect(heard).toEqual(['logout', 'login', 'active']);
  });

  it('ignores any other message', () => {
    const heard: SessionEvent[] = [];
    sync.listen((e) => heard.push(e));
    channel.receive('delete everything');
    channel.receive({ type: 'logout' });
    channel.receive(null);
    expect(heard).toEqual([]);
  });

  it('closes the channel when the app goes away', () => {
    TestBed.resetTestingModule();
    expect(channel.closed).toBe(true);
  });
});

describe('SessionSync in a browser without BroadcastChannel', () => {
  it('does nothing and does not fail', () => {
    TestBed.configureTestingModule({ providers: [{ provide: SESSION_CHANNEL, useValue: null }] });
    const sync = TestBed.inject(SessionSync);
    expect(() => {
      sync.announce('logout');
      sync.listen(() => undefined);
    }).not.toThrow();
  });
});
