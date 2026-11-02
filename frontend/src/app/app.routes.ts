import { Routes } from '@angular/router';
import { authGuard, loginGuard, setupGuard } from './auth.guard';
import { IconName } from './shared/icon';

export interface NavItem {
  path: string;
  label: string;
  icon: IconName;
}

// The logo is the way to the Dashboard, so it has no item here. Pages load lazily.
export const NAV: readonly NavItem[] = [
  { path: 'transactions', label: 'Transactions', icon: 'transactions' },
  { path: 'recurring', label: 'Recurring', icon: 'recurring' },
  { path: 'transfers', label: 'Transfers', icon: 'transfers' },
  { path: 'people', label: 'People', icon: 'people' },
];

export const NAV_SETUP: readonly NavItem[] = [
  { path: 'accounts', label: 'Accounts', icon: 'accounts' },
  { path: 'imports', label: 'Import a statement', icon: 'upload' },
  { path: 'backup', label: 'Back up now', icon: 'download' },
  { path: 'settings', label: 'Settings', icon: 'gear' },
];

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
  { path: 'login', title: 'Log in', canActivate: [loginGuard], loadComponent: () => import('./pages/auth/login').then((m) => m.Login) },
  { path: 'setup', title: 'Set a password', canActivate: [setupGuard], loadComponent: () => import('./pages/auth/setup').then((m) => m.Setup) },
  // Every page sits behind the login.
  {
    path: '',
    canActivate: [authGuard],
    children: [
      { path: 'dashboard', title: 'Dashboard', loadComponent: () => import('./pages/dashboard/dashboard').then((m) => m.Dashboard) },
      { path: 'transactions', title: 'Transactions', loadComponent: () => import('./pages/transactions/transactions').then((m) => m.Transactions) },
      { path: 'people', title: 'People & payees', loadComponent: () => import('./pages/people/people').then((m) => m.People) },
      { path: 'accounts', title: 'Accounts', loadComponent: () => import('./pages/accounts/accounts').then((m) => m.Accounts) },
      { path: 'transfers', title: 'Transfers', loadComponent: () => import('./pages/transfers/transfers').then((m) => m.Transfers) },
      { path: 'recurring', title: 'Recurring', loadComponent: () => import('./pages/recurring/recurring').then((m) => m.Recurring) },
      { path: 'imports/history', title: 'Import history', loadComponent: () => import('./pages/history/history').then((m) => m.ImportHistory) },
      { path: 'imports', title: 'Import', loadComponent: () => import('./pages/imports/imports').then((m) => m.Imports) },
      { path: 'backup', title: 'Backup', loadComponent: () => import('./pages/backup/backup').then((m) => m.Backup) },
      { path: 'settings', title: 'Settings', loadComponent: () => import('./pages/settings/settings').then((m) => m.Settings) },
    ],
  },
  { path: '**', redirectTo: 'dashboard' },
];
