"""评分维度与阈值配置（`config/rubric.yaml`）的唯一读取入口。

契约见 interview-engine「结构化评估（rubric）」与 report「报告内容结构」。
`/api/meta` 与将来的 grader 都从这里取配置，避免两处各自解析 YAML。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

# 包内默认（随 wheel 分发到 pressme/rubric.yaml，见 pyproject force-include）
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "rubric.yaml"
# 可编辑安装（pip install -e）时包内没有默认文件，退回仓库根的 config/（engine/ 下三层到根）
REPO_PATH = Path(__file__).resolve().parents[3] / "config" / "rubric.yaml"


def resolve_path(path: str | Path | None = None) -> Path:
    """覆盖优先、包内次之、仓库兜底——三种安装形态都要能读到配置。"""
    if path:
        return Path(path)
    for candidate in (Path("config/rubric.yaml"), DEFAULT_PATH, REPO_PATH):
        if candidate.is_file():
            return candidate
    return DEFAULT_PATH


class RubricError(Exception):
    """rubric 配置缺失或非法。"""


@dataclass(frozen=True)
class Dimension:
    key: str
    display: str
    weight: float
    prompt_hint: str


@dataclass(frozen=True)
class Rubric:
    version: str
    dimensions: tuple[Dimension, ...]
    scale_min: int
    scale_max: int
    total: str
    feedback_min_chars: int
    feedback_max_chars: int
    weak: float
    strong: float
    min_samples: int


def _require(mapping: dict[str, Any], key: str, where: str) -> Any:
    if key not in mapping:
        raise RubricError(f"{where} 缺少字段 {key}")
    return mapping[key]


def _parse_dimensions(raw: Any) -> tuple[Dimension, ...]:
    if not isinstance(raw, list) or not raw:
        raise RubricError("dimensions 必须是非空列表")

    dimensions: list[Dimension] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise RubricError(f"dimensions[{index}] 必须是映射")
        key = str(_require(item, "key", f"dimensions[{index}]"))
        if key in seen:
            raise RubricError(f"dimensions 重复的 key：{key}")
        seen.add(key)
        weight = float(item.get("weight", 1.0))
        if weight <= 0:
            raise RubricError(f"dimensions[{index}].weight 必须为正数")
        dimensions.append(
            Dimension(
                key=key,
                display=str(item.get("display", key)),
                weight=weight,
                prompt_hint=str(item.get("prompt_hint", "")),
            )
        )
    return tuple(dimensions)


@lru_cache(maxsize=4)
def load(path: str | None = None) -> Rubric:
    """读取并校验 rubric 配置。缓存按路径，改配置后需重启进程。"""
    target = resolve_path(path)

    try:
        raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RubricError(
            f"无法读取 rubric 配置：{target}（{exc}）；"
            f"已尝试 CWD config/rubric.yaml、包内 {DEFAULT_PATH}、仓库 {REPO_PATH}"
        ) from exc

    if not isinstance(raw, dict):
        raise RubricError(f"rubric 配置根节点必须是映射：{target}")

    scoring = raw.get("scoring") or {}
    thresholds = raw.get("thresholds") or {}
    if not isinstance(scoring, dict) or not isinstance(thresholds, dict):
        raise RubricError("scoring / thresholds 必须是映射")

    scale_min = int(scoring.get("scale_min", 1))
    scale_max = int(scoring.get("scale_max", 5))
    if scale_min >= scale_max:
        raise RubricError(f"scoring.scale_min({scale_min}) 必须小于 scale_max({scale_max})")

    weak = float(thresholds.get("weak", 3.0))
    strong = float(thresholds.get("strong", 4.0))
    if not scale_min <= weak < strong <= scale_max:
        raise RubricError(
            f"阈值必须落在分制区间且 weak < strong：weak={weak} strong={strong} "
            f"scale={scale_min}-{scale_max}"
        )

    return Rubric(
        version=str(raw.get("version", "1")),
        dimensions=_parse_dimensions(raw.get("dimensions")),
        scale_min=scale_min,
        scale_max=scale_max,
        total=str(scoring.get("total", "weighted_mean")),
        feedback_min_chars=int(scoring.get("feedback_min_chars", 40)),
        feedback_max_chars=int(scoring.get("feedback_max_chars", 200)),
        weak=weak,
        strong=strong,
        min_samples=max(1, int(thresholds.get("min_samples", 3))),
    )
