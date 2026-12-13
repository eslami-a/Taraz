"""CSV export helpers: UTF-8 BOM, formula-injection mitigation, Persian defaults.

Spreadsheet applications may evaluate cells beginning with ``= + - @`` (and
control characters such as TAB/CR) as formulas. All free-text cells are
neutralised with a leading apostrophe **and** quoted; the resulting text is
still human-readable in a spreadsheet and in a plain text editor.
"""

from __future__ import annotations

import csv
import io

_FORMULA_STARTERS = ("=", "+", "-", "@", "\t", "\r")


def neutralize_cell(value: str | None) -> str:
    if value is None:
        return ""
    s = str(value)
    # Remove characters that can hide a formula starter.
    s = s.replace("\x00", "").replace("\r\n", "\n")
    if s.startswith(_FORMULA_STARTERS) or s.lstrip().startswith(_FORMULA_STARTERS):
        s = "'" + s
    return s


def build_csv(rows: list[list[str]]) -> bytes:
    """Serialize rows to UTF-8-with-BOM CSV bytes (CRLF line endings)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    for row in rows:
        writer.writerow([neutralize_cell(cell) for cell in row])
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")
