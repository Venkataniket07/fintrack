import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { TestInfo } from '@playwright/test';
import { LANDSCAPE } from './layout-helpers';

// The registry of today's layout defects. layout.pw.ts marks a test as an expected failure only when
// its title equals the title built from one entry here; there is no pattern matching of any kind, so
// a defect that is not written down individually can never be hidden.

export const KNOWN_DEFECTS_FILE = join(__dirname, 'known-defects.json');
export const REPORT_ONLY_FILE = join(__dirname, 'known-report-only.json');

/** Checks that can fail in layout.pw.ts. K-8 never fails, so it is not here (see ReportOnlyGap). */
export const EXPECTED_CHECKS = ['V-1', 'V-2', 'V-4', 'T-1', 'T-2'] as const;

export interface KnownDefect {
  id: string;
  route: string;
  width: number;
  check: string;
  criterion: string;
  reason: string;
  fixedIn: string;
}

/** A measured gap in a check that only reports; it is listed, never turned into a failure. */
export interface ReportOnlyGap {
  id: string;
  route: string;
  width: number;
  check: string;
  small: number;
  total: number;
  reason: string;
  fixedIn: string;
}

/** The title layout.pw.ts gives the test for one check, route and width (V-2 carries the height too). */
export function titleOf(check: string, route: string, width: number): string {
  const size = check === 'V-2' ? `${width}x${LANDSCAPE.height}` : String(width);
  return `[${check}] ${route} @${size}`;
}

export function titleOfDefect(defect: KnownDefect): string {
  return titleOf(defect.check, defect.route, defect.width);
}

let loaded: KnownDefect[] | undefined;

export function loadKnownDefects(): KnownDefect[] {
  loaded ??= JSON.parse(readFileSync(KNOWN_DEFECTS_FILE, 'utf8')) as KnownDefect[];
  return loaded;
}

export function loadReportOnly(): ReportOnlyGap[] {
  return JSON.parse(readFileSync(REPORT_ONLY_FILE, 'utf8')) as ReportOnlyGap[];
}

/** The entry whose built title is exactly `title`; strict string equality, nothing else. */
export function findKnownDefect(
  title: string,
  defects: readonly KnownDefect[] = loadKnownDefects(),
): KnownDefect | undefined {
  return defects.find((defect) => titleOfDefect(defect) === title);
}

/** The registry entry for the running test, or undefined when the test is not a known defect. */
export function applyKnownDefect(testInfo: Pick<TestInfo, 'title'>): KnownDefect | undefined {
  return findKnownDefect(testInfo.title);
}
