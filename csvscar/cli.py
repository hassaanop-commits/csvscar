"""Command line interface: ``csvscar scan | repair | simulate``."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter

from . import __version__
from .encoding import read_table, write_table
from .excel import roundtrip, simulate_bytes
from .encoding import parse_text
from .repair import repair
from .scan import SEVERITY_ORDER, Report, Scanner, parse_widths

KIND_LABEL = {
    "scientific_notation": "long number saved in E-notation",
    "digits_zeroed": "digits after the 15th became 0",
    "leading_zero": "leading zero dropped",
    "plus_lost": "leading + dropped",
    "float_suffix": "integer written as float (.0)",
    "serial_date": "date saved as serial number",
    "code_became_date": "text code turned into a date",
    "mojibake": "UTF-8 read as Windows-1252",
    "trailing_zeros": "trailing decimal zeros dropped",
}


def format_text(report: Report, limit: int = 5) -> str:
    sev = report.by_severity()
    lines = [f"{report.path}: {report.rows} rows, encoding {report.encoding}"]
    lines += [f"  note: {n}" for n in report.notes]
    if not report.findings:
        lines.append("  no round-trip damage found")
        return "\n".join(lines)
    lines.append("  " + ", ".join(f"{sev[s]} {s}" for s in SEVERITY_ORDER if sev[s]))
    if report.signature:
        sig = ", ".join(f"{k} x{v}" for k, v in report.signature.most_common())
        lines.append(f"  signature: {sig}")
    lines.append("")
    lines.append(f"  {'column':<18} {'kind':<11} {'finding':<34} {'severity':<9} cells")
    by_col: dict[tuple, int] = Counter((f.column, f.kind, f.severity) for f in report.findings)
    kinds = {c.name: c.kind for c in report.columns}
    for (col, kind, sevr), n in sorted(by_col.items(), key=lambda x: (
            SEVERITY_ORDER.index(x[0][2]), x[0][0])):
        lines.append(f"  {col:<18} {kinds[col]:<11} {KIND_LABEL.get(kind, kind):<34} {sevr:<9} {n}")
    for col, c in report.collisions.items():
        lines.append(f"\n  {col}: {c['rows_sharing_a_value']} rows now share "
                     f"{c['distinct_values']} value{'s' if c['distinct_values'] != 1 else ''} "
                     f"(largest group {c['largest_group']}); "
                     "these keys no longer identify a row")
    lines.append("\n  examples:")
    shown = Counter()
    for f in report.findings:
        key = (f.column, f.kind)
        if shown[key] >= 1 or sum(shown.values()) >= limit * 3:
            continue
        shown[key] += 1
        arrow = f" -> {f.suggestion}" if f.suggestion else ""
        lines.append(f"    row {f.row:<5} {f.column}: {f.value}{arrow}  [{f.severity}] {f.note}")
    return "\n".join(lines)


def _scanner(args) -> Scanner:
    return Scanner(profile=args.profile, widths=parse_widths(args.width), dayfirst=args.dayfirst)


def cmd_scan(args) -> int:
    worst = 0
    reports = []
    for path in args.files:
        report = _scanner(args).scan(read_table(path), path)
        reports.append(report)
        sev = report.by_severity()
        if sev["lost"]:
            worst = max(worst, 2)
        elif sev["fixable"] or sev["inferred"]:
            worst = max(worst, 1)
    if args.format == "json":
        out = [r.to_dict() for r in reports]
        print(json.dumps(out[0] if len(out) == 1 else out, ensure_ascii=False, indent=2))
    else:
        print("\n\n".join(format_text(r) for r in reports))
    return worst if args.strict else 0


def cmd_repair(args) -> int:
    table = read_table(args.file)
    report = _scanner(args).scan(table, args.file)
    rows, changes = repair(table, report, inferred=not args.no_inferred, decimals=args.decimals)
    write_table(args.output, table.header, rows)
    if args.log:
        with open(args.log, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["row", "column", "kind", "severity", "before", "after"])
            for c in changes:
                w.writerow([c.row, c.column, c.kind, c.severity, c.before, c.after])
    lost = [f for f in report.findings if f.severity == "lost"]
    kinds = Counter(c.kind for c in changes)
    print(f"wrote {args.output}: {len(changes)} cells repaired"
          + (f" ({', '.join(f'{k} {v}' for k, v in kinds.most_common())})" if kinds else ""))
    if lost:
        cols = Counter(f.column for f in lost)
        print(f"{len(lost)} cells are not recoverable from this file "
              f"({', '.join(f'{k} {v}' for k, v in cols.most_common())}); "
              "re-export them from the source system")
    return 0


def cmd_simulate(args) -> int:
    data = open(args.file, "rb").read()
    table = parse_text(simulate_bytes(data))
    cols = set(args.number_format or [])
    rows = roundtrip(table.header, table.rows, year=args.year, number_format_cols=cols)
    write_table(args.output, table.header, rows, encoding=args.save_as)
    changed = sum(a != b for r0, r1 in zip(table.rows, rows) for a, b in zip(r0, r1))
    print(f"wrote {args.output}: {changed} cells changed by simulated Excel open/save")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="csvscar", description=(
        "Find and repair damage left in CSV files by spreadsheet round-trips."))
    p.add_argument("--version", action="version", version=f"csvscar {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--profile", choices=["generic", "pk"], default="generic",
                        help="'pk' adds Pakistani mobile-number rules")
        sp.add_argument("--width", action="append", metavar="COLUMN=N",
                        help="declare a zero-padded column width (repeatable)")
        sp.add_argument("--dayfirst", action="store_true",
                        help="read MM/DD/YY dates as DD/MM/YY")

    s = sub.add_parser("scan", help="report damaged cells")
    s.add_argument("files", nargs="+")
    s.add_argument("--format", choices=["text", "json"], default="text")
    s.add_argument("--strict", action="store_true",
                   help="exit 1 if repairable damage is found, 2 if data was lost")
    common(s)
    s.set_defaults(func=cmd_scan)

    r = sub.add_parser("repair", help="write a repaired copy and a change log")
    r.add_argument("file")
    r.add_argument("-o", "--output", required=True)
    r.add_argument("--log", help="CSV of every changed cell")
    r.add_argument("--no-inferred", action="store_true",
                   help="apply only repairs that need no pattern inference")
    r.add_argument("--decimals", action="store_true",
                   help="also restore trailing decimal zeros")
    common(r)
    r.set_defaults(func=cmd_repair)

    m = sub.add_parser("simulate", help="apply a model of Excel's CSV open/save")
    m.add_argument("file")
    m.add_argument("-o", "--output", required=True)
    m.add_argument("--number-format", action="append", metavar="COLUMN",
                   help="column re-formatted as Number before saving (repeatable)")
    m.add_argument("--year", type=int, default=2026, help="year Excel assumes for 3-4")
    m.add_argument("--save-as", choices=["utf-8", "cp1252"], default="utf-8",
                   help="'CSV UTF-8' or 'CSV (Comma delimited)'")
    m.set_defaults(func=cmd_simulate)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
