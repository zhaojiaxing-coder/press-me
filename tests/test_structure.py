"""结构守护：依赖方向单向（api/cli → 能力 → llm/embedding/core）。

规则（AGENTS「代码放置」）：
- core 不 import 能力 / 抽象层 / 接入层；
- 能力之间不 import 对方内部模块，跨域只走对方 service 公开接口；
  协议签名强制的 models 引用在 WHITELIST 显式登记（编译器强制，非自由选择）；
- llm/embedding 不 import 能力与接入层；能力不反向 import 接入层。

变异验证：种一条违规 import 必须翻红（见 tasks 记录）。
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "pressme"
CAPABILITIES = {"bank", "engine", "report", "profile"}
SEAMS = {"llm", "embedding"}
UPSTREAM = {"api", "cli"}

# 协议签名强制的跨域 models 引用：新增前先问能否改走对方 service 窄视图
WHITELIST = {
    ("engine/strategies/base.py", "pressme.bank.models"),  # Strategy.next_question 返回 Question
    ("engine/strategies/skill_first.py", "pressme.bank.models"),  # 实现同一协议
    ("engine/session.py", "pressme.bank.models"),  # question_text 读取 Question.title/body
    ("report/renderers/base.py", "pressme.engine.models"),  # ReportRenderer.render 接收 Session
    ("report/renderers/markdown.py", "pressme.engine.models"),  # 实现同一协议
    ("report/service.py", "pressme.engine.models"),  # 聚合读取 Session/Turn 与状态枚举
}

# 规格 llm-provider「消费方只面向协议编程」：引擎与报告只能经 LLMProvider 调用模型。
# 直接 import 供应商实现会让「换一家 = 一个文件 + 一行注册」失效，故单独设卡。
VENDOR_MODULES = frozenset({"pressme.llm.dashscope", "pressme.llm.ollama"})


def _pressme_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.append(node.module)
            # `from pressme.X import models` 引入的是子模块而非包根符号，
            # 必须按子模块判定，否则跨域掏内脏会借包根名义绕过守护
            for alias in node.names:
                candidate = f"{node.module}.{alias.name}"
                rel = candidate.removeprefix("pressme.").replace(".", "/")
                if (SRC / f"{rel}.py").is_file() or (SRC / rel).is_dir():
                    modules.append(candidate)
    return [m for m in modules if m == "pressme" or m.startswith("pressme.")]


def test_dependency_direction() -> None:
    violations: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        domain = rel.split("/", 1)[0]
        for module in _pressme_imports(path):
            parts = module.split(".")
            target = parts[1] if len(parts) > 1 else ""
            if domain == "core" and target in CAPABILITIES | SEAMS | UPSTREAM:
                violations.append(f"{rel}: core 反向 import {module}")
            elif domain in SEAMS and target in CAPABILITIES | UPSTREAM:
                violations.append(f"{rel}: 抽象层 import {module}")
            elif domain in CAPABILITIES and target in UPSTREAM:
                violations.append(f"{rel}: 能力反向 import 接入层 {module}")
            elif domain in CAPABILITIES and target in CAPABILITIES and target != domain:
                public = {f"pressme.{target}", f"pressme.{target}.service"}
                if module not in public and (rel, module) not in WHITELIST:
                    violations.append(f"{rel}: 跨域掏内脏 {module}（只许 {target}.service）")
    assert not violations, "依赖方向违规：\n" + "\n".join(violations)


def test_engine_and_report_do_not_import_vendor_sdk() -> None:
    violations: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        if not rel.startswith(("engine/", "report/")):
            continue
        for module in _pressme_imports(path):
            if module in VENDOR_MODULES:
                violations.append(f"{rel}: 直接 import 供应商实现 {module}")
    assert not violations, "\n".join(violations)
