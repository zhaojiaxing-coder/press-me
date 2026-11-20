"""构建 wheel 并断言关键资源随包分发（CI 用）。

本轮教训：`config/rubric.yaml` 不在 wheel 里，仓库内测试全绿、装完之后 `/api/meta` 500。
这个检查就是那条漏网之鱼的守卫——它不验证业务，只验证「打出来的包能不能跑」。

用法：python scripts/check_wheel.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REQUIRED = (
    "pressme/rubric.yaml",  # 默认评分配置：缺了 /api/meta 与 grader 都会 500
    "pressme/api/main.py",
    "pressme/cli.py",
    "pressme/bank/service.py",
    "pressme/core/db.py",
)


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory() as raw:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "wheel", str(root), "-w", raw, "--no-deps", "-q"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            print("wheel 构建失败：")
            print(result.stdout[-2000:] or result.stderr[-2000:])
            return 1

        wheels = sorted(Path(raw).glob("pressme-*.whl"))
        if not wheels:
            print("没有产出 pressme wheel")
            return 1

        names = set(zipfile.ZipFile(wheels[0]).namelist())
        missing = [item for item in REQUIRED if item not in names]
        if missing:
            print(f"wheel 缺关键文件：{missing}")
            return 1

        print(f"wheel ok：{wheels[0].name}（{len(names)} 个文件）")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
