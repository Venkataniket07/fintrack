// The specs that read source files need only these; the project has no @types/node.
declare const process: { cwd(): string };

declare module 'node:fs' {
  export function readdirSync(
    path: string,
    options: { withFileTypes: true },
  ): { name: string; isDirectory(): boolean }[];
  export function readFileSync(path: string, encoding: 'utf8'): string;
}
