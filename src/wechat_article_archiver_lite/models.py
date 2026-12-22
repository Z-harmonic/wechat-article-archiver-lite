"""Core data models for wechat-article-archiver-lite."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path


class ExportFormat(StrEnum):
    """Supported output formats for archived articles."""

    MD = "md"
    HTML = "html"
    PDF = "pdf"


@dataclass(slots=True)
class ArticleMetadata:
    """Metadata extracted from a WeChat Official Account article."""

    url: str
    canonical_url: str
    title: str
    account_name: str = "未知公众号"
    author: str = ""
    publish_time: str = ""
    digest: str = ""
    cover_url: str = ""
    biz: str | None = None
    mid: str | None = None
    idx: str | None = None


@dataclass(slots=True)
class ParsedArticle:
    """Parsed WeChat article content ready for asset localization and export."""

    meta: ArticleMetadata
    content_html: str
    raw_html: str
    image_urls: list[str] = field(default_factory=list)


@dataclass(slots=True)
class LiteConfig:
    """Runtime configuration for archiving a single article."""

    output_dir: Path = Path("output")
    formats: list[ExportFormat] = field(
        default_factory=lambda: [ExportFormat.MD, ExportFormat.HTML, ExportFormat.PDF]
    )
    image_concurrency: int = 6
    overwrite: bool = False
    obsidian: bool = False
