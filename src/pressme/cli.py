"""pressme CLI。

子命令为骨架占位：import / sync / profile / interview / report。
实现按 openspec/specs/ 规格推进，当前各子命令打印引导信息，不谎报功能。
"""

from __future__ import annotations

import typer

app = typer.Typer(help="press-me · AI 模拟面试官", no_args_is_help=True)


@app.command()
def version() -> None:
    from pressme import __version__

    typer.echo(f"pressme {__version__}")


@app.command()
def seed() -> None:
    """灌入示例题（20 条）。"""
    from scripts.seed_samples import seed as run_seed

    added, skipped = run_seed()
    typer.echo(f"示例题：新增 {added}，跳过 {skipped}")


@app.command()
def import_file(path: str) -> None:
    """导入本地 md/xml 题库（规格：question-bank）。"""
    typer.echo(f"[骨架] 将导入本地题库：{path}（实现待规格 review 后落地）")


@app.command()
def sync(folder: str = typer.Option(..., help="飞书文件夹 token")) -> None:
    """增量同步飞书文档（规格：question-bank）。"""
    typer.echo(f"[骨架] 将增量同步飞书文件夹：{folder}（实现待规格 review 后落地）")


@app.command()
def import_url(url: str) -> None:
    """一次性导入外部题库页面（规格：question-bank）。"""
    typer.echo(f"[骨架] 将导入外部页面：{url}（实现待规格 review 后落地）")


@app.command()
def profile(path: str) -> None:
    """导入简历 PDF 生成画像（规格：resume-profile）。"""
    typer.echo(f"[骨架] 将解析简历：{path}（实现待规格 review 后落地）")


@app.command()
def interview() -> None:
    """开始一场面试（规格：interview-engine）。"""
    typer.echo("[骨架] 面试引擎待实现。规格见 openspec/specs/interview-engine/spec.md")


if __name__ == "__main__":
    app()
