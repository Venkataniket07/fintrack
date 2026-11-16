# Parser fuzz suite

Run from the project root:

```powershell
.\tasks.ps1 test-backend fuzz
```

The normal backend suite (including the existing Windows/Linux CI job) discovers these tests automatically. No new dependency is required. All statements are invented; this suite opens no database and never reads `uploads/`, `backups/` or `test-data/`.

## Corpus and checks

Eleven seeds cover CSV, simple and bank-layout XLSX, BIFF/OLE XLS, six bank PDF layouts and an encrypted PDF. Generated ZIP timestamps and PDF identifiers are fixed so inputs can be rebuilt. The fixed XLS seed and its provenance are in [../fixtures/fuzz/README.md](../fixtures/fuzz/README.md).

Each seed runs 32 cases by default, including an unchanged control, empty/truncated files, byte flips, zeroed spans and appended bytes. Structure-aware mutations change CSV cells/delimiters, zipped worksheet XML and parts, OLE headers/directories/FAT and BIFF record lengths, and PDF lengths/counts/xref offsets.

The worker calls the preview's parse-and-check path through `hold_file`, then checks row counts, date order, integer money bounds, narration limits and aligned row metadata. The unchanged control must retain its expected row count. Only known input-refusal codes and password requests count as clean refusals; unexpected errors, invalid output or an unhandled child failure fail the test. Separate tests ensure the harness cannot pass by refusing everything or swallowing an exception or timeout.

## Budgets and reproduction

- Maximum input: 256 KiB.
- One spawned child per seed: 2 GiB memory ceiling, 90 seconds total, and 20 seconds without advancing to the next case (including startup).
- The production isolation runner stops and joins the child. Parsing is in-process **inside that confined child**, covering post-parse checks too; there is no nested parser process.
- Every case writes `current.<extension>` and `current.json` (seed, mutation index, random seed and SHA-256) in that test's pytest temporary directory before parsing. A failing test reports the directory. Successful batches also write `summary.json` with outcome counts. Preserve failure files before pytest's temporary-directory retention removes them.

To explore another deterministic sequence:

```powershell
$env:FINTRACK_FUZZ_SEED = 'fintrack-2'
$env:FINTRACK_FUZZ_CASES = '64'  # 8..256 per seed; time/memory limits stay fixed
.\tasks.ps1 test-backend fuzz
Remove-Item Env:FINTRACK_FUZZ_SEED, Env:FINTRACK_FUZZ_CASES
```

To replay one saved input, from `backend/`:

```powershell
..\.venv\Scripts\python.exe -m tests.fuzz.runner <path-to-current.xls>
# For the invented encrypted PDF seed, append --password test1234.
```

Replay prints the outcome or raises the unexpected error, under the same memory ceiling and a 20-second timeout. Re-run the seed's pytest case to reproduce assertions about the unchanged control's row count.

This is a bounded regression corpus, not exhaustive or coverage-guided fuzzing. XLS seeds with formulas, merged cells and multiple sheets remain future coverage; the existing hostile-input and isolation tests cover larger expansion bombs and resource-limit behavior separately.
