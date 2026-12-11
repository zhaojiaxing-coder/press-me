"""数据库引擎与会话工厂（共享内核）。

存储唯一支持 **PostgreSQL 16 + pgvector**（SQLite 已移除）：向量列是原生
`vector(1024)`，检索走 `<=>` 与 HNSW/IVFFlat 索引，不在进程内做全表余弦。
本地开发由 `make pg-up`（docker compose 的 pgvector 镜像）提供。

Base 定义在此，各域 models import 它声明表。init_db 只建「已注册到 Base.metadata」
的表——调用方（api 组合根 / seed 脚本 / 测试 conftest）负责先 import 全部域 models。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from pressme.core.config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.db_url, pool_pre_ping=True, echo=False)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)

# 当前 schema 的关键列：缺任意一个说明库是旧结构
_REQUIRED_COLUMNS: dict[str, frozenset[str]] = {
    "questions": frozenset({"excluded", "excluded_by_sync", "embedding", "embedded_at"}),
    "sessions": frozenset({"finished_reason"}),
    "interview_scores": frozenset({"dimensions_json", "profile_snapshot", "report_json"}),
    "sync_state": frozenset({"folder_token", "doc_token", "last_update_time", "missing_at"}),
}


# 向量索引：HNSW（pgvector >= 0.5）。1 万题以上全靠它把 O(N) 全扫变成近似检索。
# 过滤（excluded/topic）与 ANN 同时命中时召回会下降，必要时调 hnsw.ef_search。
_VECTOR_INDEX = (
    "CREATE INDEX IF NOT EXISTS ix_questions_embedding_hnsw "
    "ON questions USING hnsw (embedding vector_cosine_ops)"
)


def create_indexes() -> None:
    with engine.begin() as connection:
        connection.exec_driver_sql(_VECTOR_INDEX)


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
    """建扩展、建表并校验结构。幂等。调用方须先 import 各域 models 完成注册。"""
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(engine)
    create_indexes()
    assert_schema()


def reset_schema() -> None:
    """清空 public schema 并重建（破坏性，仅用于结构变更或本地重置）。"""
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP SCHEMA public CASCADE")
        connection.exec_driver_sql("CREATE SCHEMA public")
        connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(engine)
    create_indexes()


def ping() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        return False
    return True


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