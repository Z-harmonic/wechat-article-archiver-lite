"""Minimal CLI for archiving a single WeChat Official Account article."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel

from .archiver import archive_single_article
from .models import LiteConfig
from .parser import ArticleBlockedError
from .utils import parse_formats

_EPILOG = """[bold cyan]参数说明：[/bold cyan]
  -f, --format TEXT   导出格式：md / html / pdf / all（默认 md,html,pdf）
  --obsidian          Obsidian 模式：平铺 .md、共享 assets 与 ![[图片]] 双链
  -o, --output PATH   导出目录（默认 output）
  --overwrite         若目标文件已存在则覆盖重写

[bold cyan]使用示例：[/bold cyan]
  uv run wx-archive "https://mp.weixin.qq.com/s/xxxxxx"
  uv run wx-archive "https://mp.weixin.qq.com/s/xxxxxx" -f md --obsidian
  uv run wx-archive "https://mp.weixin.qq.com/s/xxxxxx" -f pdf -o ./pdfs"""

app = typer.Typer(
    name="wx-archive",
    help="轻量级微信公众号单篇文章导出工具：支持 Markdown (含 Obsidian) / HTML / PDF 与图片本地化。",
    epilog=_EPILOG,
    rich_markup_mode="rich",
    no_args_is_help=True,
)
console = Console()


@app.command(epilog=_EPILOG)
def main(
    url: Annotated[
        str,
        typer.Argument(help="微信公众号文章链接（https://mp.weixin.qq.com/s/...）"),
    ],
    formats: Annotated[
        str,
        typer.Option("--format", "-f", help="导出格式：md,html,pdf 或 all"),
    ] = "md,html,pdf",
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="导出目录"),
    ] = Path("output"),
    obsidian: Annotated[
        bool,
        typer.Option(
            "--obsidian",
            help="Obsidian 模式：平铺 .md、共享 assets 目录并使用 ![[图片]] 双链语法",
        ),
    ] = False,
    overwrite: Annotated[
        bool,
        typer.Option("--overwrite", help="覆盖已存在的文件"),
    ] = False,
) -> None:
    """下载并导出单篇微信公众号文章。"""
    if "mp.weixin.qq.com" not in url:
        console.print("[red]请输入有效的微信公众号文章链接（包含 mp.weixin.qq.com）。[/red]")
        raise typer.Exit(code=1)

    try:
        parsed_formats = parse_formats(formats)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    config = LiteConfig(
        output_dir=output,
        formats=parsed_formats,
        obsidian=obsidian,
        overwrite=overwrite,
    )

    console.print(f"正在抓取并导出：[cyan]{url}[/cyan]（格式：{formats}）")
    try:
        result = asyncio.run(archive_single_article(url, config))
    except ArticleBlockedError as exc:
        console.print(f"[red]抓取受阻：{exc}[/red]")
        raise typer.Exit(code=2) from exc
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]导出失败：{exc}[/red]")
        raise typer.Exit(code=1) from exc

    files_list = "\n".join(f"  - {p}" for p in result.files)
    console.print(
        Panel(
            f"[bold green]导出完成！[/bold green]\n"
            f"公众号：{result.account_name}\n"
            f"标题：{result.title}\n"
            f"本地化图片：{result.image_count} 张\n"
            f"输出目录：{result.target_dir}\n"
            f"生成文件：\n{files_list}",
            border_style="green",
        )
    )
