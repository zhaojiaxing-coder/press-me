"""结构守卫：旧库不做迁移，必须在启动时给出可执行指示。"""

from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine

import pressme.db as db_module


def _old_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE questions (
            id INTEGER NOT NULL PRIMARY KEY,
            title VARCHAR(500) NOT NULL,
            body TEXT NOT NULL,
            content_hash VARCHAR(64) NOT NULL UNIQUE
        );
        """
    )
    conn.commit()
    conn.close()


def test_init_db_rejects_old_schema_with_actionable_hint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with tempfile.TemporaryDirectory() as raw:
        path = Path(raw) / "old.db"
        _old_db(path)
        engine = create_engine(f"sqlite:///{path}")
        monkeypatch.setattr(db_module, "engine", engine)
        monkeypatch.setattr(db_module.settings, "db_path", path)

        with pytest.raises(RuntimeError, match="make reset-db"):
            db_module.init_db()

        engine.dispose()


def test_assert_schema_passes_on_current_schema(temp_db: None) -> None:
    """temp_db 用当前模型建表，守卫必须放行。"""
    db_module.assert_schema()
