import { HttpClient } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Category, RulesProblem } from './models/category';

@Injectable({ providedIn: 'root' })
export class CategoriesService {
  private readonly http = inject(HttpClient);

  readonly categories = signal<Category[]>([]);
  private readonly byKey = computed(() => new Map(this.categories().map((c) => [c.key, c])));

  // A failed load leaves the list empty; a row then shows its category key as it is.
  load() {
    this.http.get<Category[]>('/api/categories').subscribe({
      next: (list) => this.categories.set(list),
      error: () => this.categories.set([]),
    });
  }

  // Set when categories.yaml has a mistake and its rules are not running. A failed check shows nothing.
  readonly problem = signal<RulesProblem | null>(null);

  loadProblem() {
    this.http.get<{ problem: RulesProblem | null }>('/api/categories/problem').subscribe({
      next: (r) => this.problem.set(r.problem),
      error: () => this.problem.set(null),
    });
  }

  // True when the totals leave this category out of spend (cash taken out, tax already paid, and so on).
  leavesOut(key: string | null): boolean {
    return key !== null && (this.byKey().get(key)?.exclude_from_spend ?? false);
  }

  label(key: string): string {
    return this.byKey().get(key)?.label ?? key;
  }
}
