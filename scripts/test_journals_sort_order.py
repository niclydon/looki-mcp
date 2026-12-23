"""Unit tests for journals sort_order wire normalization.

Run: .venv/bin/python scripts/test_journals_sort_order.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from looki_mcp.tools.journals import normalize_sort_order  # noqa: E402


def test_lowercase_wire_values():
    assert normalize_sort_order("asc") == "asc"
    assert normalize_sort_order("desc") == "desc"


def test_uppercase_aliases():
    assert normalize_sort_order("ASC") == "asc"
    assert normalize_sort_order("DESC") == "desc"


def test_mixed_and_whitespace():
    assert normalize_sort_order(" Asc ") == "asc"
    assert normalize_sort_order("DeSc") == "desc"


def test_invalid_rejected():
    assert normalize_sort_order("up") is None
    assert normalize_sort_order("") is None
    assert normalize_sort_order("ascending") is None


def test_flat_params_carry_sort_lowercase():
    """OB-71679: the flat-mode wire param is `sort`, always sent lowercase."""
    from looki_mcp.tools.journals import _flat_params

    wire = normalize_sort_order("DESC")
    assert wire == "desc"
    params = _flat_params(sort=wire)
    assert params["sort"] == "desc"
    assert "sort_order" not in params and "max_days" not in params


def test_asc_is_sent_lowercase():
    from looki_mcp.tools.journals import _flat_params

    wire = normalize_sort_order("ASC")
    assert wire == "asc"
    params = _flat_params(sort=wire)
    assert params["sort"] == "asc"


def main():
    test_lowercase_wire_values()
    test_uppercase_aliases()
    test_mixed_and_whitespace()
    test_invalid_rejected()
    test_flat_params_carry_sort_lowercase()
    test_asc_is_sent_lowercase()
    print("\033[32mPASS\033[0m journals_sort_order")


if __name__ == "__main__":
    main()
