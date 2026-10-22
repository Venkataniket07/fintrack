import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, throwError } from 'rxjs';
import { AuthService } from './auth.service';

// A 401 from a data route means the session ended. /api/auth/* answers 401 for a wrong password,
// which the login form shows itself.
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  return next(req).pipe(
    catchError((e: unknown) => {
      const onAuthRoute = req.url.startsWith('/api/auth/');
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
