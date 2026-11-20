"""长任务登记簿：`202 + job_id` 契约的进度载体。

进程内单实例（单人本地工具，不做多副本），形状见 question-bank 规格的 `JobStatus`。
重启即丢进度，属预期：任务本身已被打断，重跑即可（嵌入是幂等的增量操作）。
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Literal

logger = logging.getLogger(__name__)

JobKind = Literal["embed", "import_feishu"]
JobState = Literal["running", "done", "failed"]

MAX_KEPT = 100


@dataclass
class Job:
    job_id: str
    kind: JobKind
    total: int
    processed: int = 0
    state: JobState = "running"
    failed: list[tuple[str, str]] = field(default_factory=list)
    message: str | None = None


_JOBS: OrderedDict[str, Job] = OrderedDict()
_LOCK = threading.Lock()
# 2 个 worker：单人场景下同时最多两个导入/嵌入任务，再多也没意义
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pressme-job")


def create(kind: JobKind, total: int) -> Job:
    job = Job(job_id=uuid.uuid4().hex[:12], kind=kind, total=total)
    with _LOCK:
        _JOBS[job.job_id] = job
        while len(_JOBS) > MAX_KEPT:
            _JOBS.popitem(last=False)
    return job


def get(job_id: str) -> Job | None:
    with _LOCK:
        return _JOBS.get(job_id)


def update(
    job: Job, *, processed: int | None = None, failed: tuple[str, str] | None = None
) -> None:
    """进度更新。任务在后台线程跑，字段写入在锁内完成。"""
    with _LOCK:
        if processed is not None:
            job.processed = processed
        if failed is not None:
            job.failed.append(failed)


def finish(job: Job, *, error: str | None = None) -> None:
    with _LOCK:
        if error:
            job.state = "failed"
            job.message = error
        else:
            job.state = "done"
            job.processed = job.total


def submit(func: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
    """投递到后台线程。未捕获异常一律落成 `failed` + message，不吞不崩。"""
    future = _EXECUTOR.submit(func, *args, **kwargs)
    future.add_done_callback(_log_exception)


def _log_exception(future: Any) -> None:
    error = future.exception()
    if error is not None:
        logger.exception("长任务未捕获异常", exc_info=error)


def shutdown() -> None:
    """测试与进程退出用；不影响运行期（进程结束线程自然回收）。"""
    _EXECUTOR.shutdown(wait=False, cancel_futures=True)


__all__ = ["Job", "create", "finish", "get", "submit", "update"]
