import { inject } from '@angular/core';
import { CanActivateFn, Router, UrlTree } from '@angular/router';
import { catchError, map, Observable, of } from 'rxjs';
import { AuthService, AuthStatus } from './auth.service';

// A known login is trusted until the API says otherwise (the interceptor catches a 401).
function status(auth: AuthService): Observable<AuthStatus | null> {
  const known = auth.status();
  if (known?.logged_in) return of(known);
  return auth.refresh().pipe(catchError(() => of(null)));
}

// Every page: no password yet goes to /setup, no session goes to /login.
export const authGuard: CanActivateFn = (_route, state): Observable<boolean | UrlTree> => {
  const auth = inject(AuthService);
  const router = inject(Router);
  return status(auth).pipe(
    map((s) => {
      if (s?.logged_in) return true;
      if (s && !s.password_set) return router.createUrlTree(['/setup']);
      return router.createUrlTree(['/login'], { queryParams: { next: state.url } });
    }),
  );
};

// /login and /setup send anyone who does not belong there on, so the API being down stays on /login.
export const loginGuard: CanActivateFn = (): Observable<boolean | UrlTree> => {
  const auth = inject(AuthService);
  const router = inject(Router);
  return status(auth).pipe(
    map((s) => {
      if (s?.logged_in) return router.createUrlTree(['/']);
      if (s && !s.password_set) return router.createUrlTree(['/setup']);
      return true;
    }),
  );
};

export const setupGuard: CanActivateFn = (): Observable<boolean | UrlTree> => {
  const auth = inject(AuthService);
  const router = inject(Router);
  return status(auth).pipe(
    map((s) => {
      if (s?.logged_in) return router.createUrlTree(['/']);
      if (s?.password_set) return router.createUrlTree(['/login']);
      return true;
    }),
  );
};
