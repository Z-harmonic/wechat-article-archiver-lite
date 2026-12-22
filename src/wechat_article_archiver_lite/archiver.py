"""Single-article archiving workflow without daemon listeners or batch queues."""

from __future__ import annotations

import json
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path

from .exporters import (
    PdfRenderer,
    export_html,
    export_markdown,
    export_metadata_json,
    localize_html_images,
)
from .fetcher import WeChatFetcher
from .models import ExportFormat, LiteConfig, ParsedArticle
from .parser import parse_article_html
from .utils import sanitize_filename, short_hash


@dataclass(slots=True)
class ArchiveResult:
    """Output details from archiving a single WeChat article."""

    title: str
    account_name: str
    target_dir: Path
    files: list[Path] = field(default_factory=list)
    image_count: int = 0


def _standard_article_dir(output_root: Path, parsed: ParsedArticle) -> Path:
    account_dir = sanitize_filename(
        parsed.meta.account_name, max_len=50, fallback="未知公众号"
    )
    date_prefix = (
        parsed.meta.publish_time[:10]
        if parsed.meta.publish_time and len(parsed.meta.publish_time) >= 10
        else "undated"
    )
    title_slug = sanitize_filename(parsed.meta.title, max_len=70, fallback="untitled")
    candidate = output_root / account_dir / f"{date_prefix}_{title_slug}"
    meta_file = candidate / "metadata.json"
    if meta_file.exists():
        try:
            existing = json.loads(meta_file.read_text(encoding="utf-8"))
            if existing.get("canonical_url") != parsed.meta.canonical_url:
                return (
                    output_root
                    / account_dir
                    / f"{date_prefix}_{title_slug}_{short_hash(parsed.meta.canonical_url, 6)}"
                )
        except Exception:  # noqa: BLE001
            pass
    return candidate


async def export_parsed_article(
    parsed: ParsedArticle,
    config: LiteConfig,
    fetcher: WeChatFetcher,
    pdf_renderer: PdfRenderer | None = None,
) -> ArchiveResult:
    """Localize images and export an already-parsed article according to config."""
    if config.obsidian:
        target_dir = config.output_dir / sanitize_filename(
            parsed.meta.account_name, max_len=50, fallback="未知公众号"
        )
        date_prefix = (
            parsed.meta.publish_time[:10]
            if parsed.meta.publish_time and len(parsed.meta.publish_time) >= 10
            else "undated"
        )
        title_slug = sanitize_filename(
            parsed.meta.title, max_len=70, fallback="untitled"
        )
        url_tag = short_hash(parsed.meta.canonical_url, 6)
        base_name = f"{date_prefix}_{title_slug}"
        candidate = target_dir / f"{base_name}.md"
        if candidate.exists() and not config.overwrite:
            existing_text = candidate.read_text(encoding="utf-8", errors="ignore")
            if parsed.meta.canonical_url not in existing_text:
                base_name = f"{date_prefix}_{title_slug}_{url_tag}"
        img_prefix = f"{url_tag}_"
    else:
        target_dir = _standard_article_dir(config.output_dir, parsed)
        base_name = sanitize_filename(parsed.meta.title, max_len=70, fallback="article")
        img_prefix = ""

    target_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = target_dir / "assets"

    url_to_local = await fetcher.download_images(
        parsed.image_urls,
        assets_dir,
        concurrency=config.image_concurrency,
        filename_prefix=img_prefix,
    )
    localized_html = localize_html_images(parsed.content_html, url_to_local)

    written: list[Path] = []
    if not config.obsidian:
        written.append(
            export_metadata_json(parsed.meta, target_dir / "metadata.json")
        )

    html_path: Path | None = None
    if ExportFormat.HTML in config.formats:
        html_path = export_html(
            parsed.meta, localized_html, target_dir / f"{base_name}.html"
        )
        written.append(html_path)

    if ExportFormat.MD in config.formats:
        written.append(
            export_markdown(
                parsed.meta,
                localized_html,
                target_dir / f"{base_name}.md",
                obsidian=config.obsidian,
            )
        )

    if ExportFormat.PDF in config.formats:
        if pdf_renderer is None:
            raise RuntimeError("PDF renderer not initialized")
        written.append(
            await pdf_renderer.render(
                parsed.meta,
                localized_html,
                target_dir / f"{base_name}.pdf",
                existing_html_path=html_path,
            )
        )

    return ArchiveResult(
        title=parsed.meta.title,
        account_name=parsed.meta.account_name,
        target_dir=target_dir,
        files=written,
        image_count=len(url_to_local),
    )


async def archive_single_article(url: str, config: LiteConfig) -> ArchiveResult:
    """Fetch and export a single WeChat article URL."""
    async with AsyncExitStack() as stack:
        fetcher = await stack.enter_async_context(WeChatFetcher())
        pdf_renderer = (
            await stack.enter_async_context(PdfRenderer())
            if ExportFormat.PDF in config.formats
            else None
        )
        raw_html = await fetcher.fetch_html(url)
        parsed = parse_article_html(raw_html, url)
        return await export_parsed_article(parsed, config, fetcher, pdf_renderer)
