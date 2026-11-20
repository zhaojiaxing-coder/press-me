"""rubric 配置加载：路径解析与校验。"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from pressme.engine.rubric import RubricError, load

_MINIMAL = """\
version: "test"
dimensions:
  - key: correctness
    display: 准确性
    weight: 1.0
scoring:
  scale_min: 1
  scale_max: 10
thresholds:
  weak: 3.0
  strong: 4.0
  min_samples: 3
"""


def test_load_resolves_config_from_cwd(monkeypatch: pytest.MonkeyPatch) -> None:
    """CWD 下的 config/ 优先于包内默认：用户目录的配置是显式覆盖。"""
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        (root / "config").mkdir()
        (root / "config" / "rubric.yaml").write_text(_MINIMAL, encoding="utf-8")
        monkeypatch.chdir(root)
        load.cache_clear()
        try:
            assert load().scale_max == 10
        finally:
            load.cache_clear()


def test_load_rejects_inverted_thresholds() -> None:
    with tempfile.TemporaryDirectory() as raw:
        bad = Path(raw) / "bad.yaml"
        bad.write_text(
            "dimensions:\n  - key: a\nscoring:\n  scale_min: 1\n  scale_max: 5\n"
            "thresholds:\n  weak: 4.5\n  strong: 3.0\n",
            encoding="utf-8",
        )
        with pytest.raises(RubricError, match="weak"):
            load(str(bad))


def test_load_works_from_any_cwd(monkeypatch: pytest.MonkeyPatch) -> None:
    """装完之后从任意目录启动也要能读到配置（CWD 无 config/ 时靠包内或仓库兜底）。"""
    with tempfile.TemporaryDirectory() as raw:
        monkeypatch.chdir(raw)
        load.cache_clear()
        try:
            assert load().scale_max >= 2
        finally:
            load.cache_clear()
