"""Regression guard: the app must start on Python 3.9/3.10, where `tomllib`
does not exist. A raw ModuleNotFoundError here crashed START.bat before the
banner was even printed — from the user's side "the bot does not start".
"""

from __future__ import annotations

import builtins
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_config_imports_without_tomllib(monkeypatch):
    """Importing app.config with tomllib unavailable must still work."""
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "tomllib":
            raise ModuleNotFoundError("No module named 'tomllib'", name="tomllib")
        return real_import(name, *args, **kwargs)

    # Drop any cached modules so the import path is exercised again.
    for mod in ("app.config", "app._toml_fallback"):
        sys.modules.pop(mod, None)
    monkeypatch.setattr(builtins, "__import__", fake_import)
    try:
        import app.config as config_mod  # noqa: F811

        assert config_mod.tomllib.__name__ == "app._toml_fallback"
    finally:
        monkeypatch.undo()
        for mod in ("app.config", "app._toml_fallback"):
            sys.modules.pop(mod, None)


def test_fallback_parses_the_shipped_config():
    from app import _toml_fallback as T

    data = T.load(open(ROOT / "config" / "taraz.example.toml", "rb"))
    assert data["server"]["host"] == "127.0.0.1"
    assert data["server"]["port"] == 0
    assert data["proxy"]["port"] == 10808
    assert data["tunnel"]["service_host"] == "localhost.run"
    assert data["ui"]["app_name"] == "تَراز"


def test_fallback_matches_tomllib_on_the_shipped_config():
    tomllib = pytest.importorskip("tomllib")
    from app import _toml_fallback as T

    raw = (ROOT / "config" / "taraz.example.toml").read_bytes()
    assert T.loads(raw.decode("utf-8")) == tomllib.loads(raw.decode("utf-8"))


@pytest.mark.parametrize(
    "text, expected",
    [
        ("# only a comment\n", {}),
        ("a = 1_000_000", {"a": 1_000_000}),
        ("x = 'single quotes'", {"x": "single quotes"}),
        ('x = "a # not a comment" # comment', {"x": "a # not a comment"}),
        ("[a.b]\nc = true", {"a": {"b": {"c": True}}}),
        ('token = "123456:ABC-def_ghi"', {"token": "123456:ABC-def_ghi"}),
        ("rate = 1.5", {"rate": 1.5}),
    ],
)
def test_fallback_value_parsing(text, expected):
    from app import _toml_fallback as T

    assert T.loads(text) == expected


def test_fallback_rejects_a_broken_file_loudly():
    from app import _toml_fallback as T

    with pytest.raises(T.TOMLDecodeError):
        T.loads("this is not toml")
    with pytest.raises(T.TOMLDecodeError):
        T.loads('x = "unterminated')


def test_main_has_a_version_floor_message():
    """The 3.8- guard must live in main.py, before heavy imports."""
    source = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    assert "sys.version_info < (3, 9)" in source
    assert "needs Python 3.9 or newer" in source
    # It must appear before the first `from app...` import.
    guard = source.index("sys.version_info < (3, 9)")
    first_app_import = source.index("from app.config import")
    assert guard < first_app_import


def test_start_bat_probes_the_python_version():
    """START.bat must not hand the app a too-old interpreter."""
    bat = (ROOT / "START.bat").read_text(encoding="utf-8", errors="replace")
    assert "sys.version_info>=(3,9)" in bat
    # Both launchers are probed.
    assert bat.count("sys.version_info>=(3,9)") == 2
