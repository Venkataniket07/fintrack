import { TestBed } from '@angular/core/testing';
import { SessionClock } from './session-clock';

const live = {
  password_set: true,
  logged_in: true,
  idle_seconds_left: 1500,
  session_seconds_left: 40000,
  idle_limit_seconds: 1800,
};

describe('SessionClock', () => {
  let clock: SessionClock;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    clock = TestBed.inject(SessionClock);
  });

  afterEach(() => vi.useRealTimers());

  const later = (seconds: number) => vi.setSystemTime(Date.now() + seconds * 1000);

  it('knows nothing until the server has given the times', () => {
    expect(clock.idleSecondsLeft()).toBeNull();
    expect(clock.sessionSecondsLeft()).toBeNull();
  });

  it('counts down from what the server said', () => {
    clock.learn(live);
    later(100);
    expect(clock.idleSecondsLeft()).toBe(1400);
    expect(clock.sessionSecondsLeft()).toBe(39900);
  });

  it('never reports a negative time', () => {
    clock.learn(live);
    later(50000);
    expect(clock.idleSecondsLeft()).toBe(0);
    expect(clock.sessionSecondsLeft()).toBe(0);
  });

  it('starts the idle time over on activity, but not the 12 hours', () => {
    clock.learn(live);
    later(600);
    clock.touch();
    // The server writes activity at most once a minute, so its clock can be a minute behind this one.
    expect(clock.idleSecondsLeft()).toBe(1800 - 60);
    expect(clock.sessionSecondsLeft()).toBe(40000 - 600);
  });

  it('ignores activity before the limit is known', () => {
    clock.touch();
    expect(clock.idleSecondsLeft()).toBeNull();
  });

  it('forgets everything for a status without a session or without times', () => {
    clock.learn(live);
    clock.learn({ password_set: true, logged_in: false });
    expect(clock.idleSecondsLeft()).toBeNull();
    clock.learn(live);
    clock.learn({ password_set: true, logged_in: true });
    expect(clock.sessionSecondsLeft()).toBeNull();
  });

  it('forgets everything on clear', () => {
    clock.learn(live);
    clock.clear();
    clock.touch();
    expect(clock.idleSecondsLeft()).toBeNull();
  });
});
