import {
  ChangeDetectionStrategy,
  Component,
  OnInit,
  effect,
  inject,
  untracked,
} from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { AuthService } from './auth.service';
import { CategoriesService } from './categories.service';
import { NAV } from './app.routes';
import { HealthService } from './health.service';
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
