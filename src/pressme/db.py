"""数据库引擎与会话工厂。SQLite 默认；换 PostgreSQL 只需改 db_url。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session, sessionmaker

from pressme.config import settings

engine = create_engine(
    f"sqlite:///{settings.db_path}",
    connect_args={"check_same_thread": False},
    echo=False,
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


# 当前 schema 的关键列：缺任意一个说明库是旧结构
_REQUIRED_COLUMNS: dict[str, frozenset[str]] = {
    "questions": frozenset({"excluded", "embedding", "embedded_at"}),
    "interview_scores": frozenset({"dimensions_json", "profile_snapshot"}),
}


def assert_schema() -> None:
    """结构不匹配时立刻失败，并给出可执行指示（不做历史数据迁移）。"""
    inspector = inspect(engine)
    for table, required in _REQUIRED_COLUMNS.items():
        if not inspector.has_table(table):
            continue
        existing = {column["name"] for column in inspector.get_columns(table)}
        missing = required - existing
        if missing:
            raise RuntimeError(
                f"数据库结构过旧：{table} 缺少 {sorted(missing)}。"
                " 本项目不迁移历史数据（旧库视为脏数据），请执行 `make reset-db` 重建。"
            )


def init_db() -> None:
    """建表并校验结构。幂等，可重复调用。"""
    from pressme.models import Base

    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    assert_schema()


@contextmanager
def session_scope() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
