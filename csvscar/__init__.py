"""csvscar: find and repair the damage spreadsheets leave in CSV files."""
from .encoding import Table, fix_mojibake, read_table
from .repair import repair
from .scan import Finding, Report, Scanner, scan

__version__ = "0.1.0"
__all__ = ["Table", "Finding", "Report", "Scanner", "scan", "repair", "read_table",
           "fix_mojibake", "__version__"]
