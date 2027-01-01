import { Dialog } from '@angular/cdk/dialog';
import { DOCUMENT } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  Injector,
  OnInit,
  afterNextRender,
  computed,
  effect,
  inject,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { NAV, NAV_SETUP } from './app.routes';
import { AuthService, safeNext } from './auth.service';
import { CategoriesService } from './categories.service';
import { HealthService } from './health.service';
import { NavSheet, SheetAction } from './nav-sheet';
import { ReloginService } from './relogin';
import { SessionEvent, SessionSync } from './session-sync';
import { SessionWarning } from './session-warning';
import { Icon } from './shared/icon';
import { ImportLauncher } from './shared/open-import';
import { openSettings } from './shared/open-settings';
import { Snackbar, SnackbarHost } from './shared/snackbar';
import { WaitingService } from './waiting.service';
import { Rail } from './rail';
import { ImportsService } from './imports.service';

// A tab hidden for less than this has not slept; a short look away is not worth a request.
const WAKE_AFTER_MS = 30_000;

const isAuthPage = (url: string) => /^\/(login|setup)(?:[/?#]|$)/.test(url);

// The name of the page on screen, for the top bar on a phone.
const titleFor = (url: string) =>
  [...NAV, ...NAV_SETUP].find((i) => url.split(/[/?#]/)[1] === i.path)?.label ?? '';

@Component({
  imports: [RouterOutlet, RouterLink, RouterLinkActive, Icon, SessionWarning, Rail, SnackbarHost],
  selector: 'app-root',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    '[class.bare]': '!showShell()',
    '(document:click)': 'outside($event)',
    '(document:keydown)': 'shortcut($event)',
  },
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
  private readonly importer = inject(ImportLauncher);
  private readonly injector = inject(Injector);
  private readonly profile = viewChild<ElementRef<HTMLElement>>('profile');
  private readonly profileButton = viewChild<ElementRef<HTMLButtonElement>>('profileButton');
  private hiddenAt: number | null = null;
  private lastPath: string | null = null;

  protected readonly tabs = [NAV[0], NAV[1], NAV_SETUP[1]]; // Overview, Transactions, Rules; the rest are in More
  protected readonly profileOpen = signal(false);
  protected readonly sheetOpen = signal(false);
  protected readonly searching = signal(false); // on a phone the search box takes the top bar
  protected readonly pageTitle = signal(titleFor(this.router.url));
  private readonly onAuthPage = signal(isAuthPage(this.router.url));
  protected readonly showShell = computed(() => this.auth.loggedIn() && !this.onAuthPage());

  constructor() {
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
        this.pageTitle.set(titleFor(e.urlAfterRedirects));
        this.waiting.load(true);
        this.focusNewPage(e.urlAfterRedirects);
      }
    });
    inject(SessionSync).listen((event) => this.heard(event));
    const onVisibility = () => this.visibility();
    this.doc.addEventListener('visibilitychange', onVisibility);
    inject(DestroyRef).onDestroy(() =>
      this.doc.removeEventListener('visibilitychange', onVisibility),
    );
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
        if (!s.logged_in) this.expiredHere();
      },
      error: () => undefined,
    });
  }

  // A new page takes focus on `main`, so a keyboard and a screen reader start at its top. Only a change of path
  // counts: a filter or a search changes the query, and the person is still working where they were. The first
  // page of a visit keeps the browser's own start, and a dialog that is open keeps its focus.
  private focusNewPage(url: string) {
    const path = url.split(/[?#]/)[0];
    const moved = this.lastPath !== null && path !== this.lastPath;
    this.lastPath = path;
    if (!moved || isAuthPage(path)) return;
    afterNextRender(
      () => {
        if (this.dialog.openDialogs.length === 0) this.doc.getElementById('main')?.focus();
      },
      { injector: this.injector },
    );
  }

  // The skip link is a plain "#main" link, which with <base href="/"> would load the Overview. Focus goes to main
  // here instead, and the address stays as it is.
  protected skipToMain(event: Event) {
    event.preventDefault();
    this.doc.getElementById('main')?.focus();
  }

  // The server ended the session under an open page, found out by "Stay logged in" or on waking. The page stays
  // where it is and the login box opens over it (the same box a refused request opens); until it is answered the
  // box covers the page, and the server refuses its data anyway. A login page has nothing to keep.
  protected expiredHere() {
    if (isAuthPage(this.router.url)) {
      this.ended();
      return;
    }
    this.auth.holdForLogin();
    this.relogin.ask().subscribe();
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

  // The bottom bar's More sheet holds the pages it has no room for. What it asks for happens once it has closed, so
  // focus is back on the More button first.
  protected openSheet(e: Event) {
    const opener = e.currentTarget as HTMLElement;
    this.sheetOpen.set(true);
    const ref = this.dialog.open<SheetAction | undefined>(NavSheet, {
      panelClass: ['ft-dialog', 'ft-sheet'],
      backdropClass: 'ft-dialog-backdrop',
      ariaLabel: 'More',
      restoreFocus: opener,
    });
    ref.closed.subscribe((action) => {
      this.sheetOpen.set(false);
      if (action === 'import') void this.importer.open(opener);
      else if (action === 'settings') void openSettings(this.dialog, this.bar, 'security', opener);
      else if (action === 'logout') this.logout();
    });
  }

  // Import is a popup over the page on screen, not a page of its own.
  protected importStatement(e: Event) {
    void this.importer.open(e.currentTarget as HTMLElement);
  }

  // Enter opens Transactions with the words typed; blank text does nothing.
  protected search(event: Event, box: HTMLInputElement) {
    event.preventDefault();
    const q = box.value.trim();
    this.searching.set(false);
    if (q) void this.router.navigate(['/transactions'], { queryParams: { q } });
  }

  protected openSearch(box: HTMLInputElement) {
    this.searching.set(true);
    afterNextRender(() => box.focus(), { injector: this.injector });
  }

  // Ctrl K goes to the search box until there is a command menu. A key with a modifier is exempt from the
  // single-key rule.
  protected shortcut(event: KeyboardEvent) {
    if (!this.showShell() || !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k')
      return;
    if (this.relogin.isOpen() || this.dialog.openDialogs.length > 0) return;
    event.preventDefault();
    const box = this.doc.getElementById('top-search');
    if (box instanceof HTMLInputElement) this.openSearch(box);
  }

  // The popup loads when first wanted. Focus goes back to the button that opened it, which stays on screen.
  protected async openSettings(from?: HTMLElement) {
    const button = from ?? this.profileButton()?.nativeElement;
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
