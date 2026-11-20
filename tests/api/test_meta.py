"""口径下发：前端需要的分制、权重与字数上限只由后端提供。"""

from __future__ import annotations

from typing import NoReturn

import pytest
from fastapi.testclient import TestClient

from pressme.api.main import app
from pressme.core.config import settings
from pressme.engine import rubric
from pressme.engine.rubric import RubricError, load


def test_meta_exposes_runtime_contract() -> None:
    payload = TestClient(app).get("/api/meta").json()

    assert payload["max_answer_chars"] == settings.max_answer_chars
    assert payload["max_questions"] == settings.max_questions
    assert payload["rubric"]["scale_min"] == 1
    assert payload["rubric"]["scale_max"] == 5
    assert [dim["key"] for dim in payload["rubric"]["dimensions"]] == [
        "correctness",
        "depth",
        "communication",
        "authenticity",
    ]


def test_rubric_thresholds_loaded_from_yaml() -> None:
    config = load()

    assert config.scale_min < config.scale_max
    assert config.scale_min <= config.weak < config.strong <= config.scale_max
    assert config.min_samples >= 1


def test_meta_reports_rubric_error_as_http_detail(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(path: str | None = None) -> NoReturn:
        raise RubricError("rubric 配置缺失")

    monkeypatch.setattr(rubric, "load", broken)
    resp = TestClient(app).get("/api/meta")
    assert resp.status_code == 500
    assert "rubric 配置缺失" in resp.json()["detail"]
