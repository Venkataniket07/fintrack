import { DOCUMENT } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  effect,
  inject,
  untracked,
} from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { AuthService, safeNext } from './auth.service';
import { CategoriesService } from './categories.service';
import { NAV } from './app.routes';
import { HealthService } from './health.service';
import { ReloginService } from './relogin';
import { SessionEvent, SessionSync } from './session-sync';
import { SessionWarning } from './session-warning';
import { Icon } from './shared/icon';

// A tab hidden for less than this has not slept; the idle limit is half an hour, so a short look away is not
// worth a request.
const WAKE_AFTER_MS = 30_000;

@Component({
  imports: [RouterOutlet, RouterLink, RouterLinkActive, Icon, SessionWarning],
  selector: 'app-root',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.bare]': '!auth.loggedIn()' },
  styleUrl: './app.scss',
  templateUrl: './app.html',
})
export class App implements OnInit {
  protected readonly nav = NAV;
  protected readonly health = inject(HealthService);
  protected readonly auth = inject(AuthService);
  protected readonly cats = inject(CategoriesService);
  private readonly router = inject(Router);
  private readonly relogin = inject(ReloginService);
  private readonly doc = inject(DOCUMENT);
  private hiddenAt: number | null = null;

  constructor() {
    // The rules file is checked once a session exists; the answer comes from a route that needs one.
    effect(() => {
      if (this.auth.loggedIn()) untracked(() => this.cats.loadProblem());
    });
    inject(SessionSync).listen((event) => this.heard(event));
    const onVisibility = () => this.visibility();
    this.doc.addEventListener('visibilitychange', onVisibility);
    inject(DestroyRef).onDestroy(() => this.doc.removeEventListener('visibilitychange', onVisibility));
  }

  // Timers in a hidden tab are slowed or stopped, and a sleeping computer stops them, so on waking this tab asks
  // the server how long is left instead of trusting its own count.
  private visibility() {
    if (this.doc.visibilityState === 'hidden') {
      this.hiddenAt ??= Date.now();
      return;
    }
    const slept = this.hiddenAt !== null && Date.now() - this.hiddenAt >= WAKE_AFTER_MS;
    this.hiddenAt = null;
    if (!slept || !this.auth.loggedIn()) return;
    this.auth.refresh().subscribe({
      next: (s) => {
        if (!s.logged_in) this.ended();
      },
      error: () => undefined,
    });
  }

  protected ended() {
    const here = this.router.url;
    this.relogin.dismiss(); // its reads fail as they would have; the login page is where this tab goes
    this.auth.expire();
    if (!here.startsWith('/login') && !here.startsWith('/setup')) {
      void this.router.navigate(['/login'], { queryParams: { next: here } });
    }
  }

  // The session is shared by every tab of the browser, so another tab's logout ends this one too, and its
  // requests keep this one's idle time from running out. A login is checked with the API instead of assumed.
  private heard(event: SessionEvent) {
    const here = this.router.url;
    const onLoginPage = here.startsWith('/login') || here.startsWith('/setup');
    if (event === 'active') {
      this.auth.heardActive();
    } else if (event === 'logout') {
      if (this.auth.loggedIn()) this.ended();
    } else if (!this.auth.loggedIn()) {
      this.auth.refresh().subscribe({
        next: (s) => {
          if (!s.logged_in || !onLoginPage) return;
          const next = this.router.parseUrl(here).queryParams['next'] as string | undefined;
          void this.router.navigateByUrl(safeNext(next ?? null));
        },
        error: () => undefined,
      });
    }
  }

  ngOnInit() {
    this.health.check();
  }

  protected logout() {
    this.auth.logout().subscribe({
      next: () => void this.router.navigateByUrl('/login'),
      // The server may already have ended the session; the login screen is still the right place.
      error: () => {
        this.auth.expire();
        void this.router.navigateByUrl('/login');
      },
    });
  }
}
