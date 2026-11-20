"""灌入示例题（20 条，data/samples/questions.jsonl → data/pressme.db）。

幂等：按 content_hash 跳过已存在的题，可重复执行。
"""

from __future__ import annotations

import json
from pathlib import Path

from pressme.bank.models import Question
from pressme.core.db import init_db, session_scope
from pressme.core.hashing import content_hash
from pressme.engine import models as _engine_models  # noqa: F401  建表注册（组合根职责）
from pressme.profile import models as _profile_models  # noqa: F401  建表注册
from pressme.report import models as _report_models  # noqa: F401  建表注册

SAMPLE_FILE = Path(__file__).resolve().parent.parent / "data" / "samples" / "questions.jsonl"


def seed() -> tuple[int, int]:
    init_db()
    added = skipped = 0
    with session_scope() as session:
        for line in SAMPLE_FILE.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            q = json.loads(line)
            h = content_hash(q["title"], q["body"])
            exists = session.query(Question).filter_by(content_hash=h).first()
            if exists:
                skipped += 1
                continue
            session.add(
                Question(
                    title=q["title"],
                    body=q["body"],
                    answer=q.get("answer"),
                    topic=q.get("topic", "未分类"),
                    difficulty=q.get("difficulty", "medium"),
                    source=q.get("source", "sample"),
                    tags=",".join(q.get("tags", [])),
                    content_hash=h,
                )
            )
            added += 1
    return added, skipped


if __name__ == "__main__":
    a, s = seed()
    print(f"示例题入库完成：新增 {a} 条，跳过 {s} 条")
