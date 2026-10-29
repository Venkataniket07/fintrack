import { HttpErrorResponse, HttpInterceptorFn, HttpResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, switchMap, tap, throwError } from 'rxjs';
import { AuthService } from './auth.service';
import { ReloginService } from './relogin';

// A 401 from a data route means the session ended. /api/auth/* answers 401 for a wrong password (the password
// change excepted), which the login form shows itself. A data route that answers is activity to the server, so it restarts
// the idle time here too; the auth routes tell the times themselves, and the health check needs no session.
// A read that was refused waits for a login box over the page and then asks again: asking twice changes
// nothing. A write is never asked again, because it may have been applied before the session ended: the box
// opens so the person can log in, and the page gets the failure and offers its own Retry.
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  const relogin = inject(ReloginService);
  // The password change needs a session and answers a wrong current password with 403, so its 401 is a lapse.
  const onAuthRoute = req.url.startsWith('/api/auth/') && req.url !== '/api/auth/password';
  return next(req).pipe(
    tap((event) => {
      if (event instanceof HttpResponse && !onAuthRoute && req.url !== '/api/health') auth.active();
    }),
    catchError((e: unknown) => {
      if (e instanceof HttpErrorResponse && e.status === 401 && !onAuthRoute) {
        const here = router.url;
        const onLoginPage = here.startsWith('/login') || here.startsWith('/setup');
        if (!onLoginPage) {
          auth.lapsed();
          if (req.method !== 'GET') relogin.writeRefused();
          const loggedIn = relogin.ask();
          if (req.method === 'GET') {
            return loggedIn.pipe(switchMap((ok) => (ok ? next(req) : throwError(() => e))));
          }
          return throwError(() => e);
        }
        auth.expire();
      }
      return throwError(() => e);
    }),
  );
};
