"""Benchmark: damage a clean export three ways, then measure scan + repair.

Round-trips
  libreoffice  real LibreOffice Calc, headless: open as Windows-1252 with
               "detect special numbers", save as UTF-8 CSV "as shown"
  pandas       real pandas: read_csv() with default type inference, to_csv()
  excel-sim    csvscar's model of Excel (documented rules, not Excel itself),
               payment_ref re-formatted as Number before saving

Usage: python bench/run_bench.py [rows]   (writes bench/results.md)
"""
from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from make_data import HEADER, generate  # noqa: E402

from csvscar.encoding import parse_text, read_table, write_table  # noqa: E402
from csvscar.excel import roundtrip, simulate_bytes  # noqa: E402
from csvscar.repair import repair  # noqa: E402
from csvscar.scan import Scanner  # noqa: E402


def libreoffice(src: str, workdir: str) -> str | None:
    exe = shutil.which("soffice")
    if not exe:
        return None
    out = os.path.join(workdir, "lo")
    subprocess.run([exe, "--headless", "--infilter=CSV:44,34,1,1,,1033,false,true",
                    "--convert-to", "csv:Text - txt - csv (StarCalc):44,34,76,1,,1033,false,true,true",
                    src, "--outdir", out], check=True, capture_output=True, timeout=180)
    return os.path.join(out, os.path.basename(src))


def pandas_rt(src: str, workdir: str) -> str | None:
    try:
        import pandas as pd
    except ImportError:
        return None
    dst = os.path.join(workdir, "pandas.csv")
    pd.read_csv(src).to_csv(dst, index=False)
    return dst


def excel_sim(src: str, workdir: str) -> str:
    table = parse_text(simulate_bytes(open(src, "rb").read()))
    rows = roundtrip(table.header, table.rows, number_format_cols={"payment_ref"})
    dst = os.path.join(workdir, "excel.csv")
    write_table(dst, table.header, rows)
    return dst


def evaluate(clean: list[list[str]], path: str, profile: str) -> dict:
    table = read_table(path)
    assert table.header == HEADER, table.header
    report = Scanner(profile=profile).scan(table, path)
    fixed, _ = repair(table, report)
    fixed_dec, _ = repair(table, report, decimals=True)
    flagged = defaultdict(set)
    sev = {}
    for f in report.findings:
        flagged[f.column].add(f.row)
        sev[(f.row, f.column)] = f.severity
    per_col = {}
    totals = Counter()
    for j, col in enumerate(HEADER):
        damaged = {i for i, (a, b) in enumerate(zip(clean, table.rows), 1) if a[j] != b[j]}
        hit = damaged & flagged[col]
        false = flagged[col] - damaged
        repaired = {i for i in damaged if fixed[i - 1][j] == clean[i - 1][j]}
        repaired_dec = {i for i in damaged if fixed_dec[i - 1][j] == clean[i - 1][j]}
        lost = {i for i in hit if sev[(i, col)] == "lost"}
        broke = {i for i in range(1, len(clean) + 1) if i not in damaged
                 and fixed[i - 1][j] != clean[i - 1][j]}
        if damaged or false:
            per_col[col] = dict(damaged=len(damaged), flagged=len(hit), false=len(false),
                                repaired=len(repaired), lost=len(lost), broke=len(broke),
                                repaired_dec=len(repaired_dec))
        totals.update(damaged=len(damaged), flagged=len(hit), false=len(false),
                      repaired=len(repaired), lost=len(lost), broke=len(broke),
                      repaired_dec=len(repaired_dec))
    return {"per_col": per_col, "totals": totals,
            "collisions": report.collisions, "signature": report.signature}


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%" if b else "n/a"


def main(n: int = 2000) -> None:
    work = tempfile.mkdtemp(prefix="csvscar-bench-")
    src = os.path.join(work, "orders.csv")
    clean = generate(n)
    with open(src, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(HEADER)
        w.writerows(clean)
    scenarios = {"clean (control)": src, "libreoffice": libreoffice(src, work),
                 "pandas": pandas_rt(src, work), "excel-sim": excel_sim(src, work)}
    out = io.StringIO()
    out.write(f"{n} rows x {len(HEADER)} columns = {n * len(HEADER)} cells\n\n")
    out.write("| round-trip | profile | damaged cells | flagged | false flags | "
              "repaired exactly | repaired with --decimals | flagged lost | repairs that broke a cell |\n")
    out.write("|---|---|---:|---:|---:|---:|---:|---:|---:|\n")
    detail = {}
    for name, path in scenarios.items():
        if path is None:
            out.write(f"| {name} | – | skipped (tool not installed) ||||||\n")
            continue
        for profile in ("generic", "pk"):
            r = evaluate(clean, path, profile)
            t = r["totals"]
            out.write(f"| {name} | {profile} | {t['damaged']} | {t['flagged']} "
                      f"({pct(t['flagged'], t['damaged'])}) | {t['false']} | {t['repaired']} "
                      f"({pct(t['repaired'], t['damaged'])}) | {t['repaired_dec']} | {t['lost']} | "
                      f"{t['broke']} |\n")
            if profile == "pk":
                detail[name] = r
    for name, r in detail.items():
        if not r["per_col"]:
            continue
        out.write(f"\n**{name}** (profile pk)\n\n| column | damaged | flagged | false | "
                  "repaired | lost |\n|---|---:|---:|---:|---:|---:|\n")
        for col, d in r["per_col"].items():
            out.write(f"| {col} | {d['damaged']} | {d['flagged']} | {d['false']} | "
                      f"{d['repaired']} | {d['lost']} |\n")
        for col, c in r["collisions"].items():
            out.write(f"\n{col}: {c['rows_sharing_a_value']} rows now share "
                      f"{c['distinct_values']} values (largest group {c['largest_group']})\n")
        if r["signature"]:
            out.write("\nsignature: " + ", ".join(f"{k} x{v}" for k, v in
                                                   r["signature"].most_common()) + "\n")
    text = out.getvalue()
    print(text)
    with open(os.path.join(os.path.dirname(__file__), "results.md"), "w") as fh:
        fh.write(text)
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
