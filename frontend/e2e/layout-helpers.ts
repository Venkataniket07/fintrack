import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

// Constants and in-page measurements for layout.pw.ts.

export const WIDTHS = [320, 360, 390, 414, 768, 820, 1024, 1280, 1440, 1920] as const;
export const HEIGHT = 900;
export const LANDSCAPE = { width: 844, height: 390 } as const;
export const PHONE_WIDTHS = [320, 360, 390, 414] as const;
export const TOUCH_WIDTH = 390;
export const MIN_TARGET = 44;

/** Static paths declared in app.routes.ts (no leading slash; '' is the root redirect). */
export function routePaths(): string[] {
  const source = readFileSync(resolve(__dirname, '../src/app/app.routes.ts'), 'utf8');
  // The NAV lists have `path:` entries too; the set removes the repeats.
  return [...new Set([...source.matchAll(/\bpath:\s*'([^']*)'/g)].map((m) => m[1]))];
}

export interface RouteSpec {
  path: string;
  /** Shows money, so the amount check (T-1) runs on it. */
  amounts: boolean;
  /** The seeded data must produce at least one amount; zero means the finder is blind, not the page clean. */
  amountsRequired: boolean;
}

// Routes behind the logged-in shell, in the order of app.routes.ts. `amounts` comes from the
// templates: tx-list rows, dashboard KPI/figure cells, account balances, app-money on
// people/recurring/transfers/import history. Rules, jobs and schedules print no money.
export const SHELL_ROUTES: readonly RouteSpec[] = [
  { path: '/dashboard', amounts: true, amountsRequired: true },
  { path: '/transactions', amounts: true, amountsRequired: true },
  { path: '/people', amounts: true, amountsRequired: true },
  { path: '/accounts', amounts: true, amountsRequired: true },
  { path: '/transfers', amounts: true, amountsRequired: false },
  { path: '/recurring', amounts: true, amountsRequired: true },
  { path: '/rules', amounts: false, amountsRequired: false },
  { path: '/rules/history', amounts: false, amountsRequired: false },
  { path: '/jobs', amounts: false, amountsRequired: false },
  { path: '/jobs/schedules', amounts: false, amountsRequired: false },
  { path: '/imports/history', amounts: true, amountsRequired: false },
];

/** `/` redirects to the Dashboard; it gets the document check so the entry point cannot escape. */
export const ROOT_ROUTE = '/';
/** Outside the shell; opened without the saved login. */
export const LOGIN_ROUTE = '/login';

/** Phone-first screens that also run in landscape (V-2). */
export const LANDSCAPE_ROUTES = ['/transactions', '/rules', '/dashboard'] as const;

// Static routes that no test opens, with the reason. A route in app.routes.ts must be here or in
// the lists above; layout.pw.ts asserts it.
export const SKIPPED_ROUTES: Readonly<Record<string, string>> = {
  setup:
    'Only reachable on a server with no password; the seeded server is already set up and the guard redirects away.',
  'rules/preview/:runId':
    'Needs a run id from a real rules preview run; there is no static address to open.',
  '**': 'Wildcard redirect to the Dashboard, not a page.',
};

/** Which static route a path in the lists above stands for: '' for the root, no leading slash. */
export function routeKey(path: string): string {
  return path.replace(/^\//, '');
}

export type ProbeJob =
  | { kind: 'document' }
  | { kind: 'offenders' }
  | { kind: 'amounts' }
  | { kind: 'rows' }
  | { kind: 'targets'; min: number };

export interface Described {
  element: string;
  left: number;
  right: number;
  width: number;
  height: number;
  text: string;
}

export interface DocumentSizes {
  scrollWidth: number;
  clientWidth: number;
  innerWidth: number;
}

export interface OffenderReport {
  total: number;
  shown: Described[];
  /** Offenders inside a scroll region that is not a labelled, focusable one; named because they are the usual cause. */
  unlabelledScrollers: string[];
}

export interface AmountReport {
  count: number;
  failures: Array<
    Described & {
      problem: string;
      scrollWidth: number;
      clientWidth: number;
      textOverflow: string;
    }
  >;
}

export interface CellReport {
  present: boolean;
  shown: boolean;
  text: string;
  length: number;
  visibleChars: number;
  boxWidth: number;
  charWidth: number;
}

export interface RowReport {
  id: string;
  payee: CellReport;
  category: CellReport;
  account: CellReport;
  amount: { shown: boolean; text: string };
}

export interface RowsReport {
  rows: RowReport[];
  accountColumn: boolean;
}

export interface TargetReport {
  interactive: number;
  small: number;
  byTag: Record<string, number>;
  worst: Described[];
  coarse: boolean;
}

/**
 * Runs inside the page (page.evaluate serialises it), so it must not use anything from this module.
 * One function, several jobs, so the small helpers are written once.
 */
export function probe(job: ProbeJob): unknown {
  const doc = document.documentElement;
  const vw = doc.clientWidth;
  const tenth = (n: number): number => Math.round(n * 10) / 10;

  const describe = (el: Element): string => {
    const parts: string[] = [];
    let node: Element | null = el;
    for (let depth = 0; node && node !== document.body && depth < 4; depth++) {
      let part = node.tagName.toLowerCase();
      if (node.id) part += `#${node.id}`;
      for (const cls of [...node.classList].filter((c) => !c.startsWith('ng-')).slice(0, 3))
        part += `.${cls}`;
      const role = node.getAttribute('role');
      if (role) part += `[role=${role}]`;
      parts.unshift(part);
      node = node.parentElement;
    }
    return parts.join(' > ');
  };

  const full = (el: Element): Described => {
    const r = el.getBoundingClientRect();
    return {
      element: describe(el),
      left: tenth(r.left),
      right: tenth(r.right),
      width: tenth(r.width),
      height: tenth(r.height),
      text: (el.textContent ?? '').replace(/\s+/g, ' ').trim().slice(0, 40),
    };
  };

  // Not laid out, or a one-pixel visually hidden helper (.sr-only): neither can overflow or be tapped.
  const rendered = (el: Element): boolean => {
    const r = el.getBoundingClientRect();
    if (r.width <= 1 && r.height <= 1) return false;
    const cs = getComputedStyle(el);
    return cs.display !== 'none' && cs.visibility !== 'hidden';
  };

  if (job.kind === 'document') {
    const sizes: DocumentSizes = {
      scrollWidth: doc.scrollWidth,
      clientWidth: doc.clientWidth,
      innerWidth: window.innerWidth,
    };
    return sizes;
  }

  if (job.kind === 'offenders') {
    const root = document.querySelector('main') ?? document.body;
    const bad = new Set<Element>();
    for (const el of root.querySelectorAll('*')) {
      if (!rendered(el)) continue;
      // The one allowed exception: inside a labelled, keyboard-focusable scroll region.
      if (el.parentElement?.closest('[role="region"][aria-label][tabindex="0"]')) continue;
      if (el.getBoundingClientRect().right > vw + 0.5) bad.add(el);
    }
    // Report the outermost ones; the children of an offender only repeat it.
    const outer = [...bad].filter((el) => !(el.parentElement && bad.has(el.parentElement)));
    const scrollers = new Set<string>();
    for (const el of outer) {
      for (let a = el.parentElement; a && a !== root; a = a.parentElement) {
        const cs = getComputedStyle(a);
        if (cs.overflowX === 'auto' || cs.overflowX === 'scroll') {
          scrollers.add(`${describe(a)} (overflow-x ${cs.overflowX})`);
          break;
        }
      }
    }
    const report: OffenderReport = {
      total: bad.size,
      shown: outer.slice(0, 6).map(full),
      unlabelledScrollers: [...scrollers].slice(0, 4),
    };
    return report;
  }

  if (job.kind === 'amounts') {
    // An amount element is one whose whole text is an amount: "₹1,234.00", "−₹10.50", "+₹5.00 Cr".
    const pattern = /^[+−-]?₹[\d,]+(\.\d+)?(\s*(Dr|Cr))?$/;
    const isAmount = (el: Element): boolean =>
      pattern.test((el.textContent ?? '').replace(/\s+/g, ' ').trim());
    const found = [...document.querySelectorAll('body *')].filter(
      (el) => isAmount(el) && rendered(el) && !(el.parentElement && isAmount(el.parentElement)),
    );
    const failures: AmountReport['failures'] = [];
    for (const el of found) {
      const cs = getComputedStyle(el);
      const problems: string[] = [];
      if (cs.textOverflow === 'ellipsis') problems.push('text-overflow is ellipsis');
      if (el.clientWidth > 0 && el.scrollWidth > el.clientWidth)
        problems.push(`scrollWidth ${el.scrollWidth} > clientWidth ${el.clientWidth}`);
      // Inline elements have no clientWidth; what matters is a hidden-overflow ancestor cutting them.
      const r = el.getBoundingClientRect();
      for (let a = el.parentElement; a && a !== document.documentElement; a = a.parentElement) {
        const acs = getComputedStyle(a);
        if (acs.overflowX !== 'hidden' && acs.overflowX !== 'clip') continue;
        const ar = a.getBoundingClientRect();
        if (r.right > ar.right + 0.5 || r.left < ar.left - 0.5) {
          problems.push(`cut by ${describe(a)} (${tenth(ar.left)} to ${tenth(ar.right)})`);
          break;
        }
      }
      if (problems.length)
        failures.push({
          ...full(el),
          problem: problems.join('; '),
          scrollWidth: el.scrollWidth,
          clientWidth: el.clientWidth,
          textOverflow: cs.textOverflow,
        });
    }
    const report: AmountReport = { count: found.length, failures };
    return report;
  }

  if (job.kind === 'rows') {
    const canvas = document.createElement('canvas').getContext('2d');
    const ignored = '.sr-only, .mark, [aria-hidden="true"]';
    const visibleTextNodes = (el: Element): Text[] => {
      const out: Text[] = [];
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
        acceptNode: (node) => {
          const skip = node.parentElement?.closest(ignored);
          return skip && el.contains(skip) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
        },
      });
      for (let n = walker.nextNode(); n; n = walker.nextNode())
        if ((n.textContent ?? '').trim()) out.push(n as Text);
      return out;
    };

    const cell = (row: Element, selector: string): CellReport => {
      const el = row.querySelector(selector);
      const empty: CellReport = {
        present: !!el,
        shown: false,
        text: '',
        length: 0,
        visibleChars: 0,
        boxWidth: 0,
        charWidth: 0,
      };
      if (!el) return empty;
      const cs = getComputedStyle(el);
      const shown = rendered(el);
      const nodes = visibleTextNodes(el);
      const text = nodes
        .map((n) => n.textContent ?? '')
        .join(' ')
        .replace(/\s+/g, ' ')
        .trim();
      if (!shown || !text) return { ...empty, shown, text, length: text.length };

      // Inline elements are as wide as their text, so the room they have is their parent's.
      const boxEl = cs.display === 'inline' && el.parentElement ? el.parentElement : el;
      const br = boxEl.getBoundingClientRect();
      const bcs = getComputedStyle(boxEl);
      let left = br.left + parseFloat(bcs.paddingLeft);
      let right = br.right - parseFloat(bcs.paddingRight);
      // A clamped cell (overflow hidden) also cuts text below it.
      const clipsDown = bcs.overflowY !== 'visible';
      const top = clipsDown ? br.top : -Infinity;
      const bottom = clipsDown ? br.bottom : Infinity;
      // A parent that clips sideways (overflow hidden) cuts the text even if the cell itself is wide.
      for (let a = boxEl.parentElement; a; a = a.parentElement) {
        const acs = getComputedStyle(a);
        const ar = a.getBoundingClientRect();
        if (acs.overflowX !== 'visible') {
          left = Math.max(left, ar.left);
          right = Math.min(right, ar.right);
        }
        if (a === row) break;
      }

      let visibleChars = 0;
      const range = document.createRange();
      for (const node of nodes) {
        const data = node.textContent ?? '';
        for (let i = 0; i < data.length; i++) {
          if (!data[i].trim()) continue;
          range.setStart(node, i);
          range.setEnd(node, i + 1);
          const cr = range.getBoundingClientRect();
          if (
            cr.width > 0 &&
            cr.left >= left - 0.5 &&
            cr.right <= right + 0.5 &&
            cr.top >= top - 0.5 &&
            cr.bottom <= bottom + 0.5
          )
            visibleChars++;
        }
      }
      let charWidth = parseFloat(cs.fontSize) * 0.5;
      if (canvas) {
        canvas.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
        charWidth = canvas.measureText(text).width / text.length;
      }
      return {
        present: true,
        shown,
        text,
        length: text.replace(/\s/g, '').length,
        visibleChars,
        boxWidth: tenth(right - left),
        charWidth: tenth(charWidth),
      };
    };

    const list = document.querySelector('.list');
    const rows: RowReport[] = [...document.querySelectorAll('button.row[data-open]')]
      .filter(rendered)
      .map((row) => {
        const money = row.querySelector('.amt .ft-amount');
        return {
          id: row.getAttribute('data-open') ?? '',
          payee: cell(row, '.rt'),
          category: cell(row, '.category'),
          account: cell(row, '.acct'),
          amount: {
            shown: !!money && rendered(money),
            text: (money?.textContent ?? '').trim(),
          },
        };
      });
    const report: RowsReport = { rows, accountColumn: !list?.classList.contains('no-account') };
    return report;
  }

  // targets
  const selector =
    'button, a[href], input, select, textarea, [role="button"], summary, [tabindex="0"]';
  const all = [...document.querySelectorAll(selector)].filter(
    (el) => rendered(el) && !(el instanceof HTMLInputElement && el.type === 'hidden'),
  );
  const small = all.filter((el) => {
    const r = el.getBoundingClientRect();
    return r.width < job.min || r.height < job.min;
  });
  const byTag: Record<string, number> = {};
  for (const el of small) {
    const key =
      el.tagName.toLowerCase() + (el.getAttribute('role') ? `[${el.getAttribute('role')}]` : '');
    byTag[key] = (byTag[key] ?? 0) + 1;
  }
  const side = (el: Element): number => {
    const r = el.getBoundingClientRect();
    return Math.min(r.width, r.height);
  };
  const report: TargetReport = {
    interactive: all.length,
    small: small.length,
    byTag,
    worst: [...small]
      .sort((a, b) => side(a) - side(b))
      .slice(0, 5)
      .map(full),
    coarse: window.matchMedia('(pointer: coarse)').matches,
  };
  return report;
}
