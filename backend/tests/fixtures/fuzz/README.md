# Parser fuzz seed

`base.xls` is the invented 29-row workbook from the production-review probe kit (`plan/probes/seeds/base.xls`). It was originally generated with xlwt; running the suite does not require xlwt. It contains no real statement data. Keep this small fixed binary as the BIFF/OLE seed; CSV, XLSX and PDF seeds are generated from `tests/fixtures/statements.py`.
