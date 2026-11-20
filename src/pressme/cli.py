"""pressme CLI。

命令树对齐规格（architecture §6）：
`import file|url` · `sync feishu` · `profile import|edit|show` · `embed` ·
`bank stats|search|exclude|include` · `interview start|resume|end|list` · `report regen|list`

已实现：seed / import file / bank stats|search|exclude|include。
其余子命令打印「待实现」并以非零码退出——不谎报功能。
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from pressme import bank
from pressme.ingest.base import ImporterError

app = typer.Typer(help="press-me · AI 模拟面试官", no_args_is_help=True)
import_app = typer.Typer(help="导入语料（本地文件 / URL / 飞书）", no_args_is_help=True)
bank_app = typer.Typer(help="题库：统计 / 检索 / 排除标记", no_args_is_help=True)
sync_app = typer.Typer(help="增量同步", no_args_is_help=True)
profile_app = typer.Typer(help="简历画像", no_args_is_help=True)
interview_app = typer.Typer(help="面试会话", no_args_is_help=True)
report_app = typer.Typer(help="面试报告", no_args_is_help=True)

app.add_typer(import_app, name="import")
app.add_typer(bank_app, name="bank")
app.add_typer(sync_app, name="sync")
app.add_typer(profile_app, name="profile")
app.add_typer(interview_app, name="interview")
app.add_typer(report_app, name="report")


def _todo(message: str, spec: str) -> None:
    typer.echo(f"[待实现] {message}（规格：openspec/specs/{spec}）")
    raise typer.Exit(code=1)


@app.command()
def version() -> None:
    """打印版本。"""
    from pressme import __version__

    typer.echo(f"pressme {__version__}")


@app.command()
def seed() -> None:
    """灌入示例题（20 条）。"""
    from scripts.seed_samples import seed as run_seed

    added, skipped = run_seed()
    typer.echo(f"示例题：新增 {added}，跳过 {skipped}")


# ---------- import ----------


@import_app.command("file")
def import_file(path: Annotated[str, typer.Argument(help="md / xml 题库路径")]) -> None:
    """导入本地 md/xml 题库（按 content_hash 去重）。"""
    try:
        report = bank.import_file(Path(path).expanduser())
    except ImporterError as exc:
        typer.echo(f"导入失败：{exc}")
        raise typer.Exit(code=1) from exc

    typer.echo(f"来源 local:{Path(path).stem} · 专题 {report.topic}")
    typer.echo(f"新增 {report.added} / 跳过 {report.skipped} / 失败 {len(report.failed)}")
    for item in report.failed:
        typer.echo(f"  - {item.where}：{item.reason}")


@import_app.command("url")
def import_url(url: Annotated[str, typer.Argument(help="题库页面地址")]) -> None:
    """一次性导入外部题库页面。"""
    _todo(f"URL 导入（{url}）", "question-bank/spec.md")


@sync_app.command("feishu")
def sync_feishu(folder: Annotated[str, typer.Option("--folder", help="飞书文件夹 token")]) -> None:
    """增量同步飞书文档。"""
    _todo(f"飞书同步（{folder}）", "question-bank/spec.md")


# ---------- bank ----------


@bank_app.command("stats")
def bank_stats() -> None:
    """题库统计。"""
    data = bank.stats()
    typer.echo(f"题目 {data.total} · 已嵌入 {data.embedded} · 已排除 {data.excluded}")
    for topic, count in data.by_topic:
        typer.echo(f"  {topic}: {count}")


@bank_app.command("search")
def bank_search(
    query: Annotated[str, typer.Argument(help="查询词")],
    topic: Annotated[str | None, typer.Option("--topic", help="限定专题")] = None,
    limit: Annotated[int, typer.Option("--limit", help="返回条数")] = 20,
) -> None:
    """混合检索（向量未落地时按规格降级为纯 BM25）。"""
    outcome = bank.search(query, topic=topic, limit=limit)
    if outcome.degraded:
        typer.echo("[降级] 向量通道不可用，仅 BM25")
    if not outcome.hits:
        typer.echo("无命中")
        return
    for rank_index, hit in enumerate(outcome.hits, start=1):
        typer.echo(
            f"{rank_index:>2}. [{hit.score:.4f}] {hit.question.title}"
            f" · {hit.question.topic} · {hit.question.source}"
        )


@bank_app.command("exclude")
def bank_exclude(
    ids: Annotated[list[int] | None, typer.Argument(help="题目 id，可多个")] = None,
    source: Annotated[str | None, typer.Option("--source", help="按来源批量排除")] = None,
) -> None:
    """标记题目不参与检索与出题（可逆）。"""
    try:
        affected = bank.set_excluded(ids=ids or None, source=source, excluded=True)
    except ValueError as exc:
        typer.echo(f"用法错误：{exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(f"已排除 {affected} 条")


@bank_app.command("include")
def bank_include(
    ids: Annotated[list[int] | None, typer.Argument(help="题目 id，可多个")] = None,
    source: Annotated[str | None, typer.Option("--source", help="按来源批量恢复")] = None,
) -> None:
    """撤销排除标记。"""
    try:
        affected = bank.set_excluded(ids=ids or None, source=source, excluded=False)
    except ValueError as exc:
        typer.echo(f"用法错误：{exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(f"已恢复 {affected} 条")


# ---------- 其余能力：显式占位 ----------


@profile_app.command("import")
def profile_import(path: Annotated[str, typer.Argument(help="简历 PDF 路径")]) -> None:
    """解析简历 PDF 生成画像。"""
    _todo(f"简历解析（{path}）", "resume-profile/spec.md")


@profile_app.command("edit")
def profile_edit() -> None:
    """人工校正当前画像。"""
    _todo("画像校正", "resume-profile/spec.md")


@profile_app.command("show")
def profile_show() -> None:
    """打印当前画像。"""
    _todo("画像查看", "resume-profile/spec.md")


@app.command()
def embed(all: Annotated[bool, typer.Option("--all", help="强制全量重嵌")] = False) -> None:
    """为语料生成向量嵌入。"""
    _todo(f"嵌入（--all={all}）", "embedding-provider/spec.md")


@interview_app.command("start")
def interview_start() -> None:
    """开始一场面试。"""
    _todo("面试引擎", "interview-engine/spec.md")


@interview_app.command("resume")
def interview_resume(session_id: Annotated[int, typer.Argument(help="会话 id")]) -> None:
    """恢复未完成的面试。"""
    _todo(f"恢复会话 {session_id}", "interview-engine/spec.md")


@interview_app.command("end")
def interview_end(session_id: Annotated[int, typer.Argument(help="会话 id")]) -> None:
    """主动结束面试。"""
    _todo(f"结束会话 {session_id}", "interview-engine/spec.md")


@interview_app.command("list")
def interview_list() -> None:
    """列出历史会话。"""
    _todo("会话列表", "interview-engine/spec.md")


@report_app.command("regen")
def report_regen(session_id: Annotated[int, typer.Argument(help="会话 id")]) -> None:
    """重新生成报告。"""
    _todo(f"重生成报告 {session_id}", "report/spec.md")


@report_app.command("list")
def report_list() -> None:
    """列出历史报告分数表。"""
    _todo("报告列表", "report/spec.md")


if __name__ == "__main__":
    app()
