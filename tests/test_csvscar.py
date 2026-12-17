import csv
import json
import os
import sys

import pytest

from csvscar import Table, fix_mojibake, read_table, repair, scan
from csvscar.cli import main
from csvscar.encoding import decode_cp1252, encode_cp1252, write_table
from csvscar.excel import coerce_cell, general_display, roundtrip, to_excel_number
from csvscar.scan import parse_widths, sci_digits

HERE = os.path.dirname(__file__)
EXAMPLES = os.path.join(HERE, "..", "examples")
sys.path.insert(0, os.path.join(HERE, "..", "bench"))


def table(header, rows):
    return Table(header, [list(r) for r in rows])


def kinds(report):
    return {(f.row, f.column): (f.kind, f.severity, f.suggestion) for f in report.findings}


# --- encoding -------------------------------------------------------------

def test_mojibake_roundtrip_urdu():
    original = "مکان 12/3، گلبرگ، لاہور"
    broken = decode_cp1252(original.encode("utf-8"))
    assert broken != original
    assert fix_mojibake(broken) == original


def test_mojibake_libreoffice_private_use_spelling():
    original = "فیصل آباد"                       # ف = D9 81, 0x81 undefined in cp1252
    broken = decode_cp1252(original.encode("utf-8")).replace("\x81", "\uf181")
    assert fix_mojibake(broken) == original


def test_mojibake_double_encoded():
    original = "café"
    once = decode_cp1252(original.encode("utf-8"))
    twice = decode_cp1252(once.encode("utf-8"))
    assert fix_mojibake(twice) == original


@pytest.mark.parametrize("text", ["café", "naïve façade", "plain ascii", "Ünïcödé ok", "لاہور"])
def test_mojibake_leaves_genuine_text(text):
    assert fix_mojibake(text) is None


def test_cp1252_codec_inverse():
    data = bytes(range(256))
    assert encode_cp1252(decode_cp1252(data)) == data


# --- excel model ------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("03001234567", "3001234567"),
    ("+923001234567", "9.23001E+11"),
    ("3520212345671", "3.52021E+12"),
    ("100000000000", "1E+11"),
    ("99999999999", "99999999999"),
    ("1250.00", "1250"),
    ("12.50", "12.5"),
    ("3-4", "4-Mar"),
    ("1/2", "2-Jan"),
    ("2/30", "2/30"),
    ("13-14", "13-14"),
    ("SEPT2", "2-Sep"),
    ("MARCH1", "1-Mar"),
    ("2026-11-05", "11/5/2026"),
    ("12-A", "12-A"),
    ("ORD-000001", "ORD-000001"),
    ("", ""),
])
def test_coerce_cell(raw, expected):
    assert coerce_cell(raw) == expected


def test_fifteen_digit_truncation_with_number_format():
    assert coerce_cell("202611160000001234", number_format=True) == "202611160000001000"
    assert str(int(to_excel_number("4111111111111111"))) == "4111111111111110"


def test_general_display_negative_and_small():
    from decimal import Decimal
    assert general_display(Decimal("-123456789012")) == "-1.23457E+11"
    assert general_display(Decimal("0.25")) == "0.25"


def test_roundtrip_respects_number_format_columns():
    rows = roundtrip(["a", "b"], [["123456789012345678", "123456789012345678"]],
                     number_format_cols={"b"})
    assert rows == [["1.23457E+17", "123456789012345000"]]


# --- scanner -----------------------------------------------------------------

def test_scientific_notation_is_lost_and_collisions_counted():
    t = table(["ref"], [["2.0261121E+017"], ["2.0261121E+017"], ["2.0261122E+017"],
                        ["202611230000000001"]])
    r = scan(t)
    k = kinds(r)
    assert k[(1, "ref")][:2] == ("scientific_notation", "lost")
    assert (4, "ref") not in k
    assert r.collisions["ref"] == {"rows_sharing_a_value": 2, "distinct_values": 1,
                                   "largest_group": 2}


def test_sci_digits_parses_both_exponent_styles():
    assert sci_digits("2.0261121E+017") == ("20261121", 18)
    assert sci_digits("9.23001E+11") == ("923001", 12)
    assert sci_digits("1.5e-05") is None


def test_small_exponent_in_measure_column_not_flagged():
    t = table(["value"], [["1.5E+03"], ["2.25"], ["3.75"], ["8.25"]])
    assert scan(t).findings == []


def test_digits_zeroed_needs_more_than_chance():
    rows = [[f"20261116{n:07d}000"] for n in range(1, 21)]
    r = scan(table(["payment_ref"], rows))
    assert {f.kind for f in r.findings} == {"digits_zeroed"}
    # one zero tail among many ordinary values is what chance predicts
    rows = [[f"2026111600000{n:05d}"] for n in range(1, 200)] + [["202611160000000000"]]
    assert scan(table(["payment_ref"], rows)).findings == []


def test_leading_zero_from_column_evidence():
    t = table(["branch_code"], [["004512"], ["010233"], ["4513"], ["10234"], ["123456"]])
    k = kinds(scan(t))
    assert k[(3, "branch_code")] == ("leading_zero", "fixable", "004513")
    assert k[(4, "branch_code")] == ("leading_zero", "fixable", "010234")
    assert (5, "branch_code") not in k


def test_leading_zero_suspect_without_evidence_and_width_override():
    rows = [["123456"], ["234567"], ["345678"], ["45678"], ["567890"]]
    k = kinds(scan(table(["branch_code"], rows)))
    assert k[(4, "branch_code")][:2] == ("leading_zero", "suspect")
    k = kinds(scan(table(["branch_code"], rows), widths={"branch_code": 6}))
    assert k[(4, "branch_code")] == ("leading_zero", "fixable", "045678")


def test_pk_profile_mobile_and_plus():
    t = table(["mobile", "whatsapp"], [["3001234567", "923001234567"],
                                        ["3211234567", "923211234567"]])
    assert scan(t).findings == []                      # generic: no evidence
    k = kinds(scan(t, profile="pk"))
    assert k[(1, "mobile")] == ("leading_zero", "fixable", "03001234567")
    assert k[(1, "whatsapp")] == ("plus_lost", "info", None)


def test_pk_plus_inferred_when_other_rows_keep_it():
    t = table(["whatsapp"], [["+923001234567"], ["923211234567"], ["+923331234567"]])
    k = kinds(scan(t, profile="pk"))
    assert k[(2, "whatsapp")] == ("plus_lost", "inferred", "+923211234567")


def test_float_suffix_then_leading_zero_repair():
    t = table(["mobile"], [["3001234567.0"], [""], ["3211234567.0"]])
    r = scan(t, profile="pk")
    rows, changes = repair(t, r)
    assert rows[0] == ["03001234567"] and rows[2] == ["03211234567"]
    assert [c.kind for c in changes][:2] == ["float_suffix", "leading_zero"]


def test_serial_date_in_date_column():
    t = table(["order_date"], [["2026-11-05"], ["46332"], ["2026-11-07"]])
    k = kinds(scan(t))
    assert k[(2, "order_date")] == ("serial_date", "fixable", "2026-11-06")


def test_code_became_date_excel_and_libreoffice():
    excel = table(["size"], [["3-Feb"], ["4-Mar"], ["13-14"], ["S"], ["M"]])
    k = kinds(scan(excel))
    assert k[(1, "size")] == ("code_became_date", "inferred", "2-3")
    assert k[(2, "size")] == ("code_became_date", "inferred", "3-4")
    lo = table(["house_no"], [["07/01/26"], ["15/2"], ["12-A"], ["03/04/26"], ["45"]])
    k = kinds(scan(lo))
    assert k[(1, "house_no")] == ("code_became_date", "inferred", "7/1")
    assert k[(4, "house_no")] == ("code_became_date", "inferred", "3/4")


def test_code_became_date_without_pattern_is_suspect():
    t = table(["size"], [["8-Jul"], ["S"], ["M"], ["L"]])
    k = kinds(scan(t))
    assert k[(1, "size")] == ("code_became_date", "suspect", None)


def test_real_date_column_not_flagged():
    t = table(["shipped"], [["5-Mar"], ["6-Mar"], ["7-Mar"], ["8-Mar"], ["9-Mar"]])
    assert scan(t).findings == []


def test_trailing_zeros_info_and_opt_in_repair():
    t = table(["amount"], [["990.5"], ["750"], ["2350.25"], ["1499.75"]])
    r = scan(t)
    assert {f.severity for f in r.findings} == {"info"}
    rows, _ = repair(t, r)
    assert rows[0] == ["990.5"]
    rows, _ = repair(t, r, decimals=True)
    assert [x[0] for x in rows] == ["990.50", "750.00", "2350.25", "1499.75"]


def test_lost_cells_are_never_changed():
    t = table(["ref"], [["2.0261121E+017"], ["2.0261122E+017"]])
    rows, changes = repair(t, scan(t))
    assert rows == t.rows and changes == []


def test_parse_widths():
    assert parse_widths(["a=5", "b_c=11"]) == {"a": 5, "b_c": 11}
    with pytest.raises(ValueError):
        parse_widths(["a=x"])


# --- end to end -------------------------------------------------------------

def test_clean_generated_export_has_no_findings(tmp_path):
    from make_data import HEADER, generate
    path = tmp_path / "clean.csv"
    write_table(str(path), HEADER, generate(500))
    for profile in ("generic", "pk"):
        assert scan(read_table(str(path)), profile=profile).findings == []


def test_simulated_excel_damage_is_found_and_repaired(tmp_path):
    from make_data import HEADER, generate
    clean = generate(400, seed=11)
    damaged = roundtrip(HEADER, clean)
    t = Table(HEADER, damaged)
    r = scan(t, profile="pk")
    fixed, _ = repair(t, r)
    col = {h: j for j, h in enumerate(HEADER)}
    for name in ("mobile", "size", "house_no"):
        j = col[name]
        assert all(f[j] == c[j] for f, c in zip(fixed, clean)), name
    lost_cols = {f.column for f in r.findings if f.severity == "lost"}
    assert {"customer_cnic", "payment_ref"} <= lost_cols


def test_example_files_scan():
    lo = scan(read_table(os.path.join(EXAMPLES, "orders_libreoffice.csv")), profile="pk")
    sig = " ".join(lo.signature)
    assert "LibreOffice" in sig and "Windows-1252" in sig
    clean = scan(read_table(os.path.join(EXAMPLES, "orders_clean.csv")), profile="pk")
    assert clean.findings == []


def test_cli_scan_json_and_strict(tmp_path, capsys):
    src = os.path.join(EXAMPLES, "orders_libreoffice.csv")
    assert main(["scan", src, "--profile", "pk", "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["lost"] == 12
    assert main(["scan", src, "--strict"]) == 2
    assert main(["scan", os.path.join(EXAMPLES, "orders_clean.csv"), "--strict"]) == 0


def test_cli_repair_writes_output_and_log(tmp_path, capsys):
    src = os.path.join(EXAMPLES, "orders_libreoffice.csv")
    out, log = tmp_path / "fixed.csv", tmp_path / "log.csv"
    assert main(["repair", src, "-o", str(out), "--log", str(log), "--profile", "pk"]) == 0
    text = capsys.readouterr().out
    assert "not recoverable" in text
    fixed = read_table(str(out))
    clean = read_table(os.path.join(EXAMPLES, "orders_clean.csv"))
    j = fixed.header.index("address_ur")
    assert [r[j] for r in fixed.rows] == [r[j] for r in clean.rows]
    with open(log, encoding="utf-8") as fh:
        assert next(csv.reader(fh)) == ["row", "column", "kind", "severity", "before", "after"]


def test_cli_simulate(tmp_path, capsys):
    out = tmp_path / "x.csv"
    src = os.path.join(EXAMPLES, "orders_clean.csv")
    assert main(["simulate", src, "-o", str(out), "--number-format", "payment_ref"]) == 0
    assert read_table(str(out)).rows == read_table(os.path.join(EXAMPLES, "orders_excel.csv")).rows


def test_non_utf8_file_is_decoded_as_cp1252(tmp_path):
    p = tmp_path / "latin.csv"
    p.write_bytes("name,city\nJosé,São Paulo\n".encode("cp1252"))
    t = read_table(str(p))
    assert t.encoding == "cp1252" and t.rows == [["José", "São Paulo"]]
    assert scan(t).findings == []
