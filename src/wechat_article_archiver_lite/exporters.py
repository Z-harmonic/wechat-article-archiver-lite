"""Exporters for Markdown (standard & Obsidian), offline HTML, and PDF."""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup
from markdownify import markdownify as html_to_markdown
from playwright.async_api import Browser, Playwright, async_playwright

from .models import ArticleMetadata

_BG_URL_RE = re.compile(r"""url\(\s*['"]?(https?://[^'")\s]+)['"]?\s*\)""", re.IGNORECASE)


def localize_html_images(content_html: str, url_to_local: dict[str, str]) -> str:
    """Rewrite remote image URLs in HTML content to localized relative asset paths."""
    if not url_to_local:
        return content_html

    soup = BeautifulSoup(content_html, "lxml")
    root = soup.select_one("#js_content") or soup.body or soup

    for img in root.find_all("img"):
        src = img.get("src")
        if isinstance(src, str) and src in url_to_local:
            img["src"] = url_to_local[src]

    for el in root.find_all(style=True):
        style_val = el.get("style")
        if not isinstance(style_val, str) or "url(" not in style_val:
            continue

        def _replace(match: re.Match[str]) -> str:
            original = html.unescape(match.group(1)).strip()
            if original.startswith("http://"):
                original = "https://" + original[len("http://"):]
            local_path = url_to_local.get(original)
            return f"url('{local_path}')" if local_path else match.group(0)

        el["style"] = _BG_URL_RE.sub(_replace, style_val)

    return str(root)


def build_offline_html(meta: ArticleMetadata, localized_html: str) -> str:
    """Build a self-contained offline HTML document around localized #js_content."""
    title_esc = html.escape(meta.title)
    account_esc = html.escape(meta.account_name)
    author_esc = html.escape(meta.author)
    pub_esc = html.escape(meta.publish_time)
    url_esc = html.escape(meta.canonical_url)

    meta_parts = [f"<span><strong>公众号：</strong>{account_esc}</span>"]
    if author_esc:
        meta_parts.append(f"<span><strong>作者：</strong>{author_esc}</span>")
    if pub_esc:
        meta_parts.append(f"<span><strong>发布时间：</strong>{pub_esc}</span>")
    meta_parts.append(
        f'<span><a href="{url_esc}" target="_blank" rel="noopener noreferrer">查看原文</a></span>'
    )
    meta_line = " &nbsp;·&nbsp; ".join(meta_parts)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title_esc}</title>
  <style>
    :root {{
      color-scheme: light;
    }}
    body {{
      margin: 0;
      padding: 32px 16px 64px;
      background: #f7f8fa;
      color: #222;
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
      line-height: 1.75;
    }}
    .article-shell {{
      max-width: 720px;
      margin: 0 auto;
      background: #ffffff;
      padding: 36px 40px 48px;
      border-radius: 10px;
      box-shadow: 0 2px 12px rgba(0, 0, 0, 0.05);
    }}
    .article-title {{
      margin: 0 0 14px;
      font-size: 24px;
      font-weight: 600;
      line-height: 1.4;
      color: #111;
    }}
    .article-meta {{
      margin-bottom: 26px;
      padding-bottom: 16px;
      border-bottom: 1px solid #eceef2;
      font-size: 13px;
      color: #666;
      line-height: 1.8;
    }}
    .article-meta a {{
      color: #576b95;
      text-decoration: none;
    }}
    #js_content {{
      visibility: visible !important;
      opacity: 1 !important;
      font-size: 16px;
      word-wrap: break-word;
      overflow-wrap: break-word;
    }}
    #js_content img {{
      max-width: 100% !important;
      height: auto !important;
      display: block;
      margin: 14px auto;
    }}
    #js_content pre, #js_content code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 13px;
    }}
    #js_content pre {{
      overflow-x: auto;
      padding: 12px 14px;
      background: #f6f8fa;
      border-radius: 6px;
    }}
    #js_content blockquote {{
      margin: 14px 0;
      padding: 8px 14px;
      border-left: 3px solid #d0d7de;
      color: #57606a;
      background: #fafbfc;
    }}
    #js_content table {{
      max-width: 100%;
      border-collapse: collapse;
    }}
    @media print {{
      body {{
        background: #ffffff;
        padding: 0;
      }}
      .article-shell {{
        max-width: none;
        box-shadow: none;
        padding: 0;
        border-radius: 0;
      }}
      img, pre, blockquote {{
        break-inside: avoid;
      }}
    }}
  </style>
</head>
<body>
  <main class="article-shell">
    <h1 class="article-title">{title_esc}</h1>
    <div class="article-meta">{meta_line}</div>
    {localized_html}
  </main>
</body>
</html>
"""


def export_html(
    meta: ArticleMetadata, localized_html: str, dest_path: Path
) -> Path:
    """Write standalone offline HTML to dest_path."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_text(build_offline_html(meta, localized_html), encoding="utf-8")
    return dest_path


def export_markdown(
    meta: ArticleMetadata,
    localized_html: str,
    dest_path: Path,
    *,
    obsidian: bool = False,
) -> Path:
    """Convert localized article HTML to Markdown with YAML frontmatter."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    archived_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    soup = BeautifulSoup(localized_html, "lxml")
    for tag in soup.select("script, style, mp-common-videosnap, qqmusic"):
        tag.decompose()

    md_body = html_to_markdown(
        str(soup),
        heading_style="ATX",
        bullets="-",
        strip=["script", "style"],
    )
    if obsidian:
        md_body = re.sub(
            r"!\[[^\]]*\]\((assets/[^)\n]+)\)",
            lambda m: f"![[{Path(m.group(1)).name}]]",
            md_body,
        )

    lines = [line.rstrip() for line in md_body.splitlines()]
    md_body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()

    frontmatter = "\n".join(
        [
            "---",
            f"title: {json.dumps(meta.title, ensure_ascii=False)}",
            f"account: {json.dumps(meta.account_name, ensure_ascii=False)}",
            f"author: {json.dumps(meta.author, ensure_ascii=False)}",
            f"publish_time: {json.dumps(meta.publish_time, ensure_ascii=False)}",
            f"source_url: {json.dumps(meta.canonical_url, ensure_ascii=False)}",
            f"archived_at: {json.dumps(archived_at, ensure_ascii=False)}",
            "---",
        ]
    )

    info_parts = [f"公众号：{meta.account_name}"]
    if meta.author:
        info_parts.append(f"作者：{meta.author}")
    if meta.publish_time:
        info_parts.append(f"发布时间：{meta.publish_time}")
    info_parts.append(f"[原文链接]({meta.canonical_url})")

    content = f"{frontmatter}\n\n# {meta.title}\n\n> {' | '.join(info_parts)}\n\n{md_body}\n"
    dest_path.write_text(content, encoding="utf-8")
    return dest_path


def export_metadata_json(meta: ArticleMetadata, dest_path: Path) -> Path:
    """Write structured article metadata to metadata.json."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "title": meta.title,
        "account_name": meta.account_name,
        "author": meta.author,
        "publish_time": meta.publish_time,
        "digest": meta.digest,
        "cover_url": meta.cover_url,
        "canonical_url": meta.canonical_url,
        "raw_url": meta.url,
        "biz": meta.biz,
        "mid": meta.mid,
        "idx": meta.idx,
    }
    dest_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return dest_path


class PdfRenderer:
    """Playwright Chromium renderer for high-fidelity PDF export."""

    def __init__(self) -> None:
        self._pw: Playwright | None = None
        self._browser: Browser | None = None

    async def __aenter__(self) -> "PdfRenderer":
        self._pw = await async_playwright().start()
        try:
            self._browser = await self._pw.chromium.launch(headless=True)
        except Exception:  # noqa: BLE001
            self._browser = await self._pw.chromium.launch(
                headless=True, channel="chrome"
            )
        return self

    async def __aexit__(self, *args: object) -> None:
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._pw is not None:
            await self._pw.stop()
            self._pw = None

    async def render(
        self,
        meta: ArticleMetadata,
        localized_html: str,
        dest_path: Path,
        *,
        existing_html_path: Path | None = None,
    ) -> Path:
        """Render localized article HTML into a PDF file using Chromium."""
        if self._browser is None:
            raise RuntimeError("PdfRenderer must be used as an async context manager")

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        temp_html: Path | None = None
        source_html = existing_html_path
        if source_html is None or not source_html.exists():
            temp_html = dest_path.parent / ".render_tmp.html"
            export_html(meta, localized_html, temp_html)
            source_html = temp_html

        page = await self._browser.new_page(viewport={"width": 1200, "height": 900})
        try:
            await page.goto(source_html.resolve().as_uri(), wait_until="load")
            await page.evaluate(
                """async () => {
                    const imgs = Array.from(document.images);
                    await Promise.all(imgs.map(img => {
                        if (img.complete) return Promise.resolve();
                        return new Promise(resolve => {
                            img.addEventListener('load', resolve, { once: true });
                            img.addEventListener('error', resolve, { once: true });
                        });
                    }));
                }"""
            )
            await page.pdf(
                path=str(dest_path),
                format="A4",
                print_background=True,
                margin={
                    "top": "16mm",
                    "bottom": "16mm",
                    "left": "14mm",
                    "right": "14mm",
                },
            )
            return dest_path
        finally:
            await page.close()
            if temp_html is not None and temp_html.exists():
                temp_html.unlink(missing_ok=True)
