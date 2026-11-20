"""pressme CLI。

只保留前端与 HTTP 做不到的一件事：**从本地文件系统批量导入语料**。
统计、检索、排除标记、面试、报告一律走 HTTP 与工作台——单人工具不需要第二套界面。

用法：
    pressme import <文件或目录>
    pressme version
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from pressme.bank import service
from pressme.bank.ingest.base import ImporterError

app = typer.Typer(help="press-me · 语料批量导入", no_args_is_help=True)


@app.command()
def version() -> None:
    """打印版本。"""
    from pressme import __version__

    typer.echo(f"pressme {__version__}")


@app.command("import")
def import_cmd(
    target: Annotated[str, typer.Argument(help="md / xml 文件，或包含它们的目录")],
) -> None:
    """导入本地 md/xml 题库（按 content_hash 去重；目录递归）。"""
    try:
        report = service.import_path(Path(target).expanduser())
    except ImporterError as exc:
        typer.echo(f"导入失败：{exc}")
        raise typer.Exit(code=1) from exc

    for item in report.files:
        name = Path(item.path).name
        typer.echo(f"{name}：新增 {item.added} / 跳过 {item.skipped} / 失败 {len(item.failed)}")

    if len(report.files) > 1:
        typer.echo(f"合计：新增 {report.added} / 跳过 {report.skipped} / 失败 {len(report.failed)}")

    for failure in report.failed:
        typer.echo(f"  - {failure.where}：{failure.reason}")


if __name__ == "__main__":
    app()
