"""Apply the reversible part of a scan report."""
from __future__ import annotations

from dataclasses import dataclass

from .encoding import Table
from .scan import FIXABLE, INFERRED, INFO, Report


@dataclass
class Change:
    row: int
    column: str
    kind: str
    severity: str
    before: str
    after: str


def repair(table: Table, report: Report, *, inferred: bool = True,
           decimals: bool = False) -> tuple[list[list[str]], list[Change]]:
    """Return repaired rows and the list of cell changes.

    ``fixable`` findings are always applied, ``inferred`` ones unless
    ``inferred=False``, ``trailing_zeros`` only with ``decimals=True``.
    Cells marked ``lost`` are never changed: the information is not in the
    file any more.
    """
    allowed = {FIXABLE}
    if inferred:
        allowed.add(INFERRED)
    rows = [list(r) for r in table.rows]
    col_index = {h: j for j, h in enumerate(table.header)}
    changes: list[Change] = []
    # Later findings on the same cell build on earlier ones (".0" then zero-pad).
    for f in report.findings:
        if f.suggestion is None:
            continue
        ok = f.severity in allowed or (decimals and f.kind == "trailing_zeros" and f.severity == INFO)
        if not ok:
            continue
        j = col_index[f.column]
        current = rows[f.row - 1][j]
        rows[f.row - 1][j] = f.suggestion
        changes.append(Change(f.row, f.column, f.kind, f.severity, current, f.suggestion))
    return rows, changes
