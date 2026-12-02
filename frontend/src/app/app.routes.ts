import { Routes } from '@angular/router';
import { authGuard, loginGuard, setupGuard } from './auth.guard';
import { IconName } from './shared/icon';

export interface NavItem {
  path: string;
  label: string;
  icon: IconName;
}

// The rail lists these, then a divider, then the set-up items. The bottom bar on a phone has Overview, Transactions
// and Rules, and the rest are in its More sheet. Pages load lazily.
export const NAV: readonly NavItem[] = [
  { path: 'dashboard', label: 'Overview', icon: 'dashboard' },
  { path: 'transactions', label: 'Transactions', icon: 'transactions' },
  { path: 'recurring', label: 'Recurring', icon: 'recurring' },
  { path: 'transfers', label: 'Transfers', icon: 'transfers' },
  { path: 'people', label: 'People', icon: 'people' },
];

export const NAV_SETUP: readonly NavItem[] = [
  { path: 'accounts', label: 'Accounts', icon: 'accounts' },
  { path: 'rules', label: 'Rules', icon: 'rules' },
  { path: 'jobs', label: 'Jobs', icon: 'jobs' },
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
      { path: 'rules', title: 'Rules', loadComponent: () => import('./pages/rules/rules').then((m) => m.Rules) },
      { path: 'rules/preview/:runId', title: 'Preview the rules', loadComponent: () => import('./pages/rules/preview').then((m) => m.RulesPreview) },
      { path: 'rules/history', title: 'Rules history', loadComponent: () => import('./pages/rules/history').then((m) => m.RulesHistory) },
      { path: 'jobs', title: 'Jobs', loadComponent: () => import('./pages/jobs/jobs').then((m) => m.Jobs) },
      { path: 'jobs/schedules', title: 'Schedules', loadComponent: () => import('./pages/jobs/schedules').then((m) => m.JobSchedules) },
      { path: 'imports/history', title: 'Import history', loadComponent: () => import('./pages/history/history').then((m) => m.ImportHistory) },
    ],
  },
  { path: '**', redirectTo: 'dashboard' },
];
