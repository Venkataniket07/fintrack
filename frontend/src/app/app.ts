import {
  ChangeDetectionStrategy,
  Component,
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
import { SessionEvent, SessionSync } from './session-sync';
import { Icon } from './shared/icon';

@Component({
  imports: [RouterOutlet, RouterLink, RouterLinkActive, Icon],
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

  constructor() {
    // The rules file is checked once a session exists; the answer comes from a route that needs one.
    effect(() => {
      if (this.auth.loggedIn()) untracked(() => this.cats.loadProblem());
    });
    inject(SessionSync).listen((event) => this.heard(event));
  }

  // The session is shared by every tab of the browser, so another tab's logout ends this one too. A login is
  // checked with the API instead of assumed.
  private heard(event: SessionEvent) {
    const here = this.router.url;
    const onLoginPage = here.startsWith('/login') || here.startsWith('/setup');
    if (event === 'logout') {
      if (!this.auth.loggedIn()) return;
      this.auth.expire();
      if (!onLoginPage) void this.router.navigate(['/login'], { queryParams: { next: here } });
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
