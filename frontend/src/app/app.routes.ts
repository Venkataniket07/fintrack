import { Routes } from '@angular/router';
import { IconName } from './shared/icon';

// Nav entries and routes share this list; pages load lazily.
export const NAV: readonly { path: string; label: string; icon: IconName }[] = [
  { path: 'dashboard', label: 'Dashboard', icon: 'dashboard' },
  { path: 'transactions', label: 'Transactions', icon: 'transactions' },
  { path: 'people', label: 'People & payees', icon: 'people' },
  { path: 'accounts', label: 'Accounts', icon: 'accounts' },
  { path: 'transfers', label: 'Transfers', icon: 'transfers' },
  { path: 'recurring', label: 'Recurring', icon: 'recurring' },
  { path: 'imports', label: 'Import', icon: 'upload' },
];

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
  { path: 'dashboard', title: 'Dashboard', loadComponent: () => import('./pages/dashboard').then((m) => m.Dashboard) },
  { path: 'transactions', title: 'Transactions', loadComponent: () => import('./pages/transactions').then((m) => m.Transactions) },
  { path: 'people', title: 'People & payees', loadComponent: () => import('./pages/people').then((m) => m.People) },
  { path: 'accounts', title: 'Accounts', loadComponent: () => import('./pages/accounts/accounts').then((m) => m.Accounts) },
  { path: 'transfers', title: 'Transfers', loadComponent: () => import('./pages/transfers').then((m) => m.Transfers) },
  { path: 'recurring', title: 'Recurring', loadComponent: () => import('./pages/recurring').then((m) => m.Recurring) },
  { path: 'imports', title: 'Import', loadComponent: () => import('./pages/imports').then((m) => m.Imports) },
  { path: '**', redirectTo: 'dashboard' },
];
