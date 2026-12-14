import { inject } from '@angular/core';
import { Router, CanActivateFn, ActivatedRouteSnapshot } from '@angular/router';
import { AuthService, Role } from '../services/auth.service';

export const authGuard: CanActivateFn = async (route: ActivatedRouteSnapshot) => {
  const authService = inject(AuthService);
  const router = inject(Router);

  const user = await authService.ensureAuthenticated();

  if (!user) {
    return router.parseUrl('/login');
  }

  const allowedRole = route.data['role'] as Role | undefined;
  
  if (allowedRole && user.role !== allowedRole) {
    const redirectPath = user.role === 'admin' 
      ? '/admin/dashboard' 
      : (user.role === 'enseignant' ? '/enseignant/dashboard' : '/student/dashboard');
    return router.parseUrl(redirectPath);
  }

  return true;
};
