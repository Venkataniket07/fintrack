import { Dialog } from '@angular/cdk/dialog';
import { DOCUMENT } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  OnInit,
  computed,
  effect,
  inject,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink, RouterOutlet } from '@angular/router';
import { AuthService, safeNext } from './auth.service';
import { CategoriesService } from './categories.service';
import { HealthService } from './health.service';
import { NavSheet } from './nav-sheet';
import { ReloginService } from './relogin';
import { SessionEvent, SessionSync } from './session-sync';
import { SessionWarning } from './session-warning';
import { ApiStatus } from './shared/api-status';
import { Icon } from './shared/icon';
import { NavLinks } from './shared/nav-links';
import { openSettings } from './shared/open-settings';
import { Snackbar, SnackbarHost } from './shared/snackbar';
import { WaitingService } from './waiting.service';
import { ImportsService } from './imports.service';

// A tab hidden for less than this has not slept; a short look away is not worth a request.
const WAKE_AFTER_MS = 30_000;

const isAuthPage = (url: string) => /^\/(login|setup)(?:[/?#]|$)/.test(url);

@Component({
  imports: [RouterOutlet, RouterLink, Icon, SessionWarning, NavLinks, ApiStatus, SnackbarHost],
  selector: 'app-root',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.bare]': '!showShell()', '(document:click)': 'outside($event)' },
  styleUrl: './app.scss',
  templateUrl: './app.html',
})
export class App implements OnInit {
  protected readonly health = inject(HealthService);
  protected readonly auth = inject(AuthService);
  protected readonly cats = inject(CategoriesService);
  protected readonly imports = inject(ImportsService);
  private readonly router = inject(Router);
  private readonly relogin = inject(ReloginService);
  private readonly waiting = inject(WaitingService);
  private readonly dialog = inject(Dialog);
  private readonly bar = inject(Snackbar);
  private readonly doc = inject(DOCUMENT);
  private readonly profile = viewChild<ElementRef<HTMLElement>>('profile');
  private readonly profileButton = viewChild<ElementRef<HTMLButtonElement>>('profileButton');
  private hiddenAt: number | null = null;

  protected readonly profileOpen = signal(false);
  private readonly onAuthPage = signal(isAuthPage(this.router.url));
  protected readonly showShell = computed(() => this.auth.loggedIn() && !this.onAuthPage());

  constructor() {
    // The rules file is checked once a session exists; the answer comes from a route that needs one.
    effect(() => {
      if (this.auth.loggedIn()) untracked(() => this.cats.loadProblem());
    });
    // The sidebar's counts follow the session, and are read again after each page change.
    effect(() => {
      const loggedIn = this.auth.loggedIn();
      untracked(() => {
        if (loggedIn) {
          this.waiting.start();
          this.waiting.load(true);
        } else {
          this.waiting.stop();
        }
      });
    });
    this.router.events.pipe(takeUntilDestroyed()).subscribe((e) => {
      if (e instanceof NavigationEnd) {
        this.onAuthPage.set(isAuthPage(e.urlAfterRedirects));
        this.waiting.load(true);
      }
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

  protected openSheet(e: Event) {
    this.dialog.open(NavSheet, {
      panelClass: 'ft-dialog',
      backdropClass: 'ft-dialog-backdrop',
      ariaLabel: 'Menu',
      restoreFocus: e.currentTarget instanceof HTMLElement ? e.currentTarget : true,
    });
  }

  // Enter opens Transactions with the words typed; blank text does nothing.
  protected search(event: Event, box: HTMLInputElement) {
    event.preventDefault();
    const q = box.value.trim();
    if (q) void this.router.navigate(['/transactions'], { queryParams: { q } });
  }

  // The popup loads when first wanted. Focus goes back to the profile button, which stays on screen after the menu closes.
  protected async openSettings() {
    const button = this.profileButton()?.nativeElement;
    this.profileOpen.set(false);
    await openSettings(this.dialog, this.bar, 'security', button);
  }

  protected closeProfile() {
    this.profileOpen.set(false);
    this.profileButton()?.nativeElement.focus();
  }

  // A press anywhere else closes the menu without taking focus back from what was pressed.
  protected outside(event: Event) {
    if (this.profileOpen() && !this.profile()?.nativeElement.contains(event.target as Node)) {
      this.profileOpen.set(false);
    }
  }

  protected logout() {
    this.profileOpen.set(false);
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
