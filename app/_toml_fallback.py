"""Minimal TOML reader for Python 3.9/3.10 (stdlib only).

`tomllib` only exists from Python 3.11. Windows machines very often still run
3.9/3.10, and `START.bat` runs whatever `py -3`/`python` resolves to — so the
import must never explode. This module implements the subset of TOML that
Taraz config files actually use:

    [section]            tables
    key = "string"       basic strings (with \" \\ \n \t escapes)
    key = 'string'       literal strings
    key = 123            integers (underscores allowed)
    key = 1.5            floats
    key = true / false   booleans
    # comment            full-line and end-of-line comments

Arrays and multi-line strings are intentionally unsupported: the bundled
config files never use them, and a loud error beats a silent misread.

The public surface matches what `config.py` needs: `load(fp)` and the
`TOMLDecodeError` exception class.
"""

from __future__ import annotations

from typing import Any, BinaryIO


class TOMLDecodeError(ValueError):
    """Raised when the file is not valid TOML (same name as tomllib's)."""


def _strip_comment(line: str) -> str:
    """Remove a trailing `#` comment, ignoring `#` inside quoted strings."""
    out = []
    quote: str | None = None
    escaped = False
    for ch in line:
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "\\" and quote == '"':
            out.append(ch)
            escaped = True
            continue
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            continue
        if ch == "#":
            break
        out.append(ch)
    return "".join(out).strip()


def _parse_value(raw: str, where: str) -> Any:
    if not raw:
        raise TOMLDecodeError(f"missing value at {where}")
    if raw[0] == '"':
        if len(raw) < 2 or raw[-1] != '"':
            raise TOMLDecodeError(f"unterminated string at {where}")
        body = raw[1:-1]
        try:
            return body.encode("utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")
        except (UnicodeDecodeError, UnicodeEncodeError):
            # No escapes in the string: use it as-is (the common case).
            return body
    if raw[0] == "'":
        if len(raw) < 2 or raw[-1] != "'":
            raise TOMLDecodeError(f"unterminated string at {where}")
        return raw[1:-1]
    low = raw.lower()
    if low in ("true", "false"):
        return low == "true"
    cleaned = raw.replace("_", "")
    try:
        return int(cleaned, 10)
    except ValueError:
        pass
    try:
        return float(cleaned)
    except ValueError:
        pass
    raise TOMLDecodeError(f"unsupported value {raw!r} at {where}")


def loads(text: str) -> dict:
    """Parse TOML text into a dict (same shape as `tomllib.loads`)."""
    data: dict[str, Any] = {}
    table = data
    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = _strip_comment(raw_line)
        if not line:
            continue
        if line.startswith("[["):
            raise TOMLDecodeError(f"arrays of tables are not supported (line {number})")
        if line.startswith("["):
            if not line.endswith("]"):
                raise TOMLDecodeError(f"bad table header (line {number})")
            name = line[1:-1].strip()
            if not name:
                raise TOMLDecodeError(f"empty table name (line {number})")
            table = data
            for part in name.split("."):
                part = part.strip()
                if not part:
                    raise TOMLDecodeError(f"bad table name {name!r} (line {number})")
                table = table.setdefault(part, {})
                if not isinstance(table, dict):
                    raise TOMLDecodeError(f"table {name!r} collides with a value (line {number})")
            continue
        if "=" not in line:
            raise TOMLDecodeError(f"expected 'key = value' (line {number})")
        key, _, value = line.partition("=")
        key = key.strip()
        if not key:
            raise TOMLDecodeError(f"empty key (line {number})")
        if key in table:
            raise TOMLDecodeError(f"duplicate key {key!r} (line {number})")
        table[key] = _parse_value(value.strip(), f"line {number}")
    return data


def load(fp: BinaryIO) -> dict:
    """Parse TOML from a binary file object (same shape as `tomllib.load`)."""
    raw = fp.read()
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise TOMLDecodeError(f"file is not valid UTF-8: {exc}") from exc
    else:  # pragma: no cover - defensive, callers pass binary handles
        text = raw
    return loads(text)
