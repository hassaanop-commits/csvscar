# csvscar

[![CI](https://github.com/hassaanop-commits/csvscar/actions/workflows/ci.yml/badge.svg)](https://github.com/hassaanop-commits/csvscar/actions/workflows/ci.yml)

Find and repair the damage a spreadsheet round-trip leaves in a CSV file, and say plainly which cells cannot be recovered.

Someone opens an export in Excel or LibreOffice, checks a few rows and saves it. The file still parses, but national ID numbers are now `3.52021E+12`, mobile numbers have lost their leading `0`, house number `7/1` is now `07/01/26`, and the Urdu address column reads `Ù…Ú©Ø§Ù†`. Nothing fails until a join, a deduplication step or a delivery goes wrong. `csvscar` reads each column as a whole, identifies these marks, repairs what the file still allows, and lists the identifiers that must be re-exported from the source system.

No dependencies. Python 3.10+.

## The problem

Spreadsheets convert text that looks like a number or a date as soon as a CSV is opened:

- Excel's General format uses scientific notation for numbers of **12 or more digits** ([Microsoft](https://support.microsoft.com/en-us/office/reset-a-number-to-the-general-format-f71c3094-4231-408b-aef9-2f9506fa3021)), and numbers keep only **15 digits of precision** ([Microsoft](https://support.microsoft.com/en-us/Excel/display-numbers-in-scientific-exponential-notation)). When the file is saved back to CSV, the displayed text is written, so the digits are gone ([Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/4925301/data-corruption-issue-when-editing-csv-files-with)). A 13-digit Pakistani CNIC, a `+92` mobile number and most bank or payment references fall in this range.
- Leading zeros are removed, and text such as `3-4` or `SEPT2` becomes a date. Microsoft has since added settings to switch these conversions off ([Microsoft 365 Insider](https://techcommunity.microsoft.com/blog/microsoft365insiderblog/control-data-conversions-in-excel-for-windows-and-mac/4215336)). Turning them off doesn't repair files that were already saved.
- In genomics the same behaviour affects gene names: about one fifth of papers with supplementary Excel gene lists contained converted names ([Ziemann et al., 2016](https://doi.org/10.1186/s13059-016-1044-7)).

Existing tools for this problem work from gene-symbol dictionaries ([Truke](https://pmc.ncbi.nlm.nih.gov/articles/5359807), [Escape Excel](https://econpapers.repec.org/RePEc:plo:pone00:0185207), [uncorrupt](https://pypi.org/project/uncorrupt/)). Business exports carry IDs, phone numbers, size codes and non-Latin text. There is no dictionary for those, so the evidence has to come from the column itself.

## How it works

Each column is classified (identifier, integer, measure, date, text) from its values and header. A finding then depends on the column. `1.5E+03` in a column of measurements is a number. `2.0261121E+017` in a column of 18-digit references is a destroyed key.

| finding | evidence | severity | repair |
|---|---|---|---|
| `scientific_notation` | E-notation in an identifier column, or any value of 12+ digits | lost | none; surviving digits reported, duplicate keys counted |
| `digits_zeroed` | 16+ digit values whose digits after the 15th are all zero, more often than chance predicts | lost | none |
| `mojibake` | text that becomes valid UTF-8 when re-encoded as Windows-1252 (Windows and LibreOffice spellings of the 5 undefined bytes are both handled; double encoding too) | fixable | decoded text |
| `float_suffix` | `3001234567.0` in an integer identifier column | fixable | strip `.0` |
| `leading_zero` | other values in the column are zero-padded to width N, or `--width COL=N`, or the `pk` mobile rule (`3XXXXXXXXX` → `03XXXXXXXXX`) | fixable | zero-pad |
| `serial_date` | 5-digit integer in a date column | fixable | ISO date (1900 date system) |
| `code_became_date` | `4-Mar` (Excel) or `03/04/26` (LibreOffice) in a text column whose other values look like `N-N` / `N/N` | inferred | `3-4`, `3/4` in the column's own style |
| `plus_lost` | `923XXXXXXXXX` in a phone column (`pk` profile) | inferred if other rows keep the `+`, else info | `+92…` only when inferred |
| `trailing_zeros` | `990.5` among values with two decimals | info | `990.50` with `--decimals` |

Cells marked **lost** are never modified: the original value is no longer in the file, and a guess would look like real data. The report also shows a round-trip **signature**, such as `E+0NN` exponents and `MM/DD/YY` dates for LibreOffice, `E+NN` and `d-Mon` for Excel, or `.0` suffixes for pandas, which tells you which tool damaged the file.

## Results

`python bench/run_bench.py` generates a clean 2,000-row order export (synthetic: CNIC, mobile, WhatsApp, Urdu address, kids' size ranges, house numbers, 18-digit payment reference, amount), damages it three ways, then scans and repairs each copy and compares every cell with the original.

- **libreoffice**: real LibreOffice Calc (headless). The file is opened as Windows-1252 with special-number detection on, then saved as UTF-8 CSV with values as shown.
- **pandas**: real pandas, `read_csv()` then `to_csv()`.
- **excel-sim**: csvscar's own model of Excel's documented behaviour (`csvscar simulate`). This is not Excel itself, so treat this row as a consistency check rather than independent evidence. `payment_ref` was re-formatted as Number before saving, which is the usual attempt to remove scientific notation.

| round-trip | profile | damaged cells | flagged | false flags | repaired exactly | repaired with --decimals | flagged lost | repairs that broke a cell |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| clean (control) | generic | 0 | 0 (n/a) | 0 | 0 (n/a) | 0 | 0 | 0 |
| clean (control) | pk | 0 | 0 (n/a) | 0 | 0 (n/a) | 0 | 0 | 0 |
| libreoffice | generic | 9889 | 6499 (65.7%) | 0 | 3014 (30.5%) | 4499 | 2000 | 0 |
| libreoffice | pk | 9889 | 9889 (100.0%) | 0 | 5014 (50.7%) | 6499 | 2000 | 0 |
| pandas | generic | 4875 | 2875 (59.0%) | 0 | 0 (0.0%) | 1485 | 0 | 0 |
| pandas | pk | 4875 | 4875 (100.0%) | 0 | 2000 (41.0%) | 3485 | 0 | 0 |
| excel-sim | generic | 14959 | 10959 (73.3%) | 3 | 4087 (27.3%) | 5572 | 5387 | 0 |
| excel-sim | pk | 14959 | 12959 (86.6%) | 3 | 6087 (40.7%) | 7572 | 5387 | 0 |

How to read it:

- **LibreOffice, `pk` profile:** all 9,889 damaged cells are flagged. Of those, 2,000 payment references are lost and 1,390 WhatsApp numbers lost their `+`, which is reported but not guessed. All of the remaining 6,499 cells are repaired exactly with `--decimals`.
- In the LibreOffice copy, 1,304 rows now share 538 payment-reference values (largest group: 7 rows), so the column can no longer be used as a key.
- **The generic profile has no way to know** that `3360530504` was a Pakistani mobile number. That explains the 65.7% and 59.0% rows. Use `--profile pk` or `--width mobile=11` for such columns.
- **excel-sim:** 2,000 cells in `order_date` changed from ISO to `11/21/2026`. The value is unchanged, so csvscar does not flag it (see Limits). The 3 false flags are payment references that really did end in `000`. From the file alone they can't be told apart from zeroed digits.

Per column, LibreOffice round-trip, `pk` profile:

| column | damaged | flagged | false | repaired | lost |
|---|---:|---:|---:|---:|---:|
| mobile | 2000 | 2000 | 0 | 2000 | 0 |
| whatsapp | 1390 | 1390 | 0 | 0 | 0 |
| address_ur | 2000 | 2000 | 0 | 2000 | 0 |
| house_no | 1014 | 1014 | 0 | 1014 | 0 |
| payment_ref | 2000 | 2000 | 0 | 0 | 2000 |
| amount | 1485 | 1485 | 0 | 0 | 0 |

The full output, including the pandas and excel-sim breakdowns, is in [`bench/results.md`](bench/results.md). The LibreOffice and pandas rows are skipped if those tools are not installed.

## Install

```bash
pip install git+https://github.com/hassaanop-commits/csvscar
```

## Usage

```console
$ csvscar scan examples/orders_libreoffice.csv --profile pk
examples/orders_libreoffice.csv: 12 rows, encoding utf-8
  12 lost, 24 fixable, 3 inferred, 19 info
  signature: UTF-8 read as Windows-1252 x12, E+0NN exponent (LibreOffice) x12, MM/DD/YY date (LibreOffice) x3

  column             kind        finding                            severity  cells
  payment_ref        identifier  long number saved in E-notation    lost      12
  address_ur         text        UTF-8 read as Windows-1252         fixable   12
  mobile             identifier  leading zero dropped               fixable   12
  house_no           text        text code turned into a date       inferred  3
  amount             measure     trailing decimal zeros dropped     info      9
  whatsapp           identifier  leading + dropped                  info      10

  payment_ref: 3 rows now share 1 value (largest group 3); these keys no longer identify a row

  examples:
    row 1     mobile: 3419456945 -> 03419456945  [fixable] Pakistani mobile number lost its leading 0
    row 1     whatsapp: 923419456945  [info] +92 number stored without its +; the original may or may not have had it
    row 1     address_ur: Ù…Ú©Ø§Ù† 3/4ØŒ Ú¯Ù„Ø¨Ø±Ú¯ØŒ ÙÛŒØµÙ„ Ø¢Ø¨Ø§Ø¯ -> مکان 3/4، گلبرگ، فیصل آباد  [fixable] UTF-8 text decoded as Windows-1252 and saved again
    row 1     house_no: 03/04/26 -> 3/4  [inferred] text code converted to a date; neighbours look like 'N/N'
    row 1     payment_ref: 2.0261116E+017  [lost] 18-digit value; only the first 8 digits survive (20261116…)
    row 2     amount: 3999 -> 3999.00  [info] other values carry 2 decimals
```

```console
$ csvscar repair examples/orders_libreoffice.csv -o fixed.csv --log changes.csv --profile pk --decimals
wrote fixed.csv: 36 cells repaired (leading_zero 12, mojibake 12, trailing_zeros 9, code_became_date 3)
12 cells are not recoverable from this file (payment_ref 12); re-export them from the source system
```

`changes.csv` records every edited cell (`row,column,kind,severity,before,after`), so a reviewer can audit the repair. Other options:

- `scan --format json` writes the full report for pipelines.
- `scan --strict` exits with 1 when repairable damage is found and 2 when data was lost, which is useful as a CI or ingestion gate.
- `--no-inferred` applies only repairs that need no pattern inference.
- `--width COLUMN=N` declares a zero-padded code.
- `--dayfirst` reads `MM/DD/YY` as `DD/MM/YY`.

To test a pipeline against Excel-style damage without Excel:

```console
$ csvscar simulate examples/orders_clean.csv -o orders_excel.csv --number-format payment_ref
wrote orders_excel.csv: 74 cells changed by simulated Excel open/save
```

Library:

```python
from csvscar import read_table, scan, repair

table = read_table("export.csv")
report = scan(table, profile="pk")
rows, changes = repair(table, report)
lost = [f for f in report.findings if f.severity == "lost"]
```

## Limits

- **Lost means lost.** E-notation and zeroed digits cannot be reversed from the file. csvscar reports how many digits survive and which rows now share a key. Recovery requires the source system.
- Without evidence in the column, a header hint or a profile, a dropped leading zero looks the same as an ordinary integer. csvscar reports `suspect` and asks for `--width` instead of guessing.
- `code_became_date` repairs depend on the column's surviving values (`13-14`, `15/2`). If every value was converted, the finding is `suspect` and nothing is changed. Gene-style names (`SEPT2`, `MARCH1`) are not reconstructed; use a gene-symbol tool for those.
- ISO dates re-displayed as `m/d/yyyy` are not flagged: the value is still correct and the original format can't be proven. Day-first locales need `--dayfirst`.
- The Excel model follows documented US-locale General-format behaviour. Other locales, custom formats and Excel's column-width-dependent display are not modelled.
- `digits_zeroed` cannot separate a real ID that ends in zeros from a zeroed one. The chance correction keeps this rare (3 of 2,000 above), but it does not reach zero.
- The `pk` profile covers Pakistani mobile numbers only (`03XX…`, `+923XX…`). Other national formats can be handled with `--width` or a new profile.

## Development

```bash
pip install -e ".[test]"
pytest -q
python bench/run_bench.py      # needs LibreOffice and pandas for the real round-trips
```

## References

- Microsoft Support, [Reset a number to the General format](https://support.microsoft.com/en-us/office/reset-a-number-to-the-general-format-f71c3094-4231-408b-aef9-2f9506fa3021): scientific notation for 12+ digits.
- Microsoft Support, [Display numbers in scientific notation](https://support.microsoft.com/en-us/Excel/display-numbers-in-scientific-exponential-notation): 15-digit precision limit.
- Microsoft 365 Insider, [Control data conversions in Excel for Windows and Mac](https://techcommunity.microsoft.com/blog/microsoft365insiderblog/control-data-conversions-in-excel-for-windows-and-mac/4215336).
- Ziemann, Eren and El-Osta, [Gene name errors are widespread in the scientific literature](https://doi.org/10.1186/s13059-016-1044-7), *Genome Biology* 17:177 (2016).
- Welsh et al., [Escape Excel: a tool for preventing gene symbol and accession conversion errors](https://econpapers.repec.org/RePEc:plo:pone00:0185207), *PLOS ONE* (2017).
- Mallona et al., [Truke, a web tool to check for and handle Excel misidentified gene symbols](https://pmc.ncbi.nlm.nih.gov/articles/5359807), *BMC Genomics* (2017).

## License

MIT © 2026 Muhammad Hassaan
