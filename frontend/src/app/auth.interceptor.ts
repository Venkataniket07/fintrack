import { HttpErrorResponse, HttpInterceptorFn, HttpResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, tap, throwError } from 'rxjs';
import { AuthService } from './auth.service';

// A 401 from a data route means the session ended. /api/auth/* answers 401 for a wrong password,
// which the login form shows itself. A data route that answers is activity to the server, so it restarts
// the idle time here too; the auth routes tell the times themselves, and the health check needs no session.
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  const onAuthRoute = req.url.startsWith('/api/auth/');
  return next(req).pipe(
    tap((event) => {
      if (event instanceof HttpResponse && !onAuthRoute && req.url !== '/api/health') auth.active();
    }),
    catchError((e: unknown) => {
      if (e instanceof HttpErrorResponse && e.status === 401 && !onAuthRoute) {
        auth.expire();
        const here = router.url;
        if (!here.startsWith('/login') && !here.startsWith('/setup')) {
          void router.navigate(['/login'], { queryParams: { next: here } });
        }
      }
      return throwError(() => e);
    }),
  );
};
