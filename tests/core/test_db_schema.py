"""结构守卫：旧库不做迁移，必须在启动时给出可执行指示。"""

from __future__ import annotations

import pytest

import pressme.core.db as db_module


def test_assert_schema_passes_on_current_schema(temp_db: None) -> None:
    db_module.assert_schema()


def test_assert_schema_reports_missing_column_with_hint(
    temp_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(db_module._REQUIRED_COLUMNS, "questions", frozenset({"nope"}))

    with pytest.raises(RuntimeError, match="make reset-db"):
        db_module.assert_schema()
