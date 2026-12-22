"""Tests for wechat-article-archiver-lite."""

from __future__ import annotations

import asyncio
from pathlib import Path

from typer.testing import CliRunner

from wechat_article_archiver_lite.archiver import export_parsed_article
from wechat_article_archiver_lite.cli import app
from wechat_article_archiver_lite.exporters import (
    PdfRenderer,
    export_html,
    export_markdown,
    localize_html_images,
)
from wechat_article_archiver_lite.models import ExportFormat, LiteConfig
from wechat_article_archiver_lite.parser import ArticleBlockedError, parse_article_html
from wechat_article_archiver_lite.utils import (
    detect_image_extension,
    normalize_wechat_url,
    parse_formats,
)

SAMPLE_ARTICLE_HTML = """<!DOCTYPE html>
<html>
<head>
  <meta property="og:description" content="文章摘要测试" />
  <meta property="og:image" content="https://mmbiz.qpic.cn/cover.jpg" />
  <title>测试标题</title>
</head>
<body>
  <h1 id="activity-name">深入理解 Python 异步编程</h1>
  <div id="meta_content">
    <span class="rich_media_meta rich_media_meta_text" id="js_author_name">张三</span>
    <a id="js_name">技术笔记</a>
    <em id="publish_time">2026-12-01</em>
  </div>
  <div class="rich_media_content" id="js_content" style="visibility: hidden; color: #333;">
    <p>第一段正文内容。</p>
    <h2>小节标题</h2>
    <p><img data-src="https://mmbiz.qpic.cn/mmbiz_png/abc123/640?wx_fmt=png" src="data:image/gif;base64,R0lGODlhAQAB" /></p>
    <pre><code>print("hello")</code></pre>
  </div>
  <script>
    var ct = "1796083200";
    var nickname = "技术笔记";
  </script>
</body>
</html>
"""


def test_normalize_url_and_formats() -> None:
    assert (
        normalize_wechat_url(
            "http://mp.weixin.qq.com/s?sn=abc&idx=1&__biz=MzA1&mid=265&chksm=999&scene=21#wechat_redirect"
        )
        == "https://mp.weixin.qq.com/s?__biz=MzA1&mid=265&idx=1&sn=abc"
    )
    assert [f.value for f in parse_formats("md,pdf")] == ["md", "pdf"]
    assert [f.value for f in parse_formats("all")] == ["md", "html", "pdf"]


def test_detect_image_extension() -> None:
    assert detect_image_extension(None, b"\x89PNG\r\n\x1a\nrest", "https://a/img") == ".png"
    assert detect_image_extension(None, b"\xff\xd8\xff\xe0", "https://a/img") == ".jpg"
    assert detect_image_extension("image/webp", b"0000", "https://a/img") == ".webp"


def test_parse_article_html_and_blocked() -> None:
    parsed = parse_article_html(
        SAMPLE_ARTICLE_HTML,
        "https://mp.weixin.qq.com/s?__biz=MzA1&mid=1&idx=1&sn=xyz&scene=21",
    )
    assert parsed.meta.title == "深入理解 Python 异步编程"
    assert parsed.meta.account_name == "技术笔记"
    assert parsed.meta.author == "张三"
    assert parsed.image_urls == ["https://mmbiz.qpic.cn/mmbiz_png/abc123/640?wx_fmt=png"]
    assert "visibility: hidden" not in parsed.content_html

    try:
        parse_article_html(
            "<html><head><style>" + ("a{}" * 1000) + "</style></head>"
            "<body>当前环境异常，完成验证后即可继续访问</body></html>",
            "https://mp.weixin.qq.com/s/1",
        )
    except ArticleBlockedError as exc:
        assert "环境异常" in str(exc)
    else:
        raise AssertionError("Expected ArticleBlockedError")


def test_exporters_standard_obsidian_and_pdf(tmp_path: Path) -> None:
    parsed = parse_article_html(SAMPLE_ARTICLE_HTML, "https://mp.weixin.qq.com/s/test123")
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir()
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c\x40\x00\x00\x00\nIDATx\x9cc`\x00\x00"
        b"\x00\x02\x00\x01\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    (assets_dir / "001_img.png").write_bytes(png_bytes)

    localized = localize_html_images(
        parsed.content_html,
        {parsed.image_urls[0]: "assets/001_img.png"},
    )
    html_path = export_html(parsed.meta, localized, tmp_path / "article.html")
    md_std = export_markdown(parsed.meta, localized, tmp_path / "std.md", obsidian=False)
    md_obs = export_markdown(parsed.meta, localized, tmp_path / "obs.md", obsidian=True)

    assert "assets/001_img.png" in md_std.read_text(encoding="utf-8")
    assert "![[001_img.png]]" in md_obs.read_text(encoding="utf-8")

    async def _render() -> Path:
        async with PdfRenderer() as renderer:
            return await renderer.render(
                parsed.meta,
                localized,
                tmp_path / "article.pdf",
                existing_html_path=html_path,
            )

    pdf_path = asyncio.run(_render())
    assert pdf_path.exists()
    assert pdf_path.read_bytes().startswith(b"%PDF-")


def test_export_parsed_article_layout(tmp_path: Path) -> None:
    parsed = parse_article_html(SAMPLE_ARTICLE_HTML, "https://mp.weixin.qq.com/s/layout1")

    class _DummyFetcher:
        async def download_images(self, image_urls, assets_dir, **kwargs):
            assets_dir.mkdir(parents=True, exist_ok=True)
            prefix = kwargs.get("filename_prefix", "")
            fname = f"{prefix}001_demo.png"
            (assets_dir / fname).write_bytes(b"png")
            return {image_urls[0]: f"assets/{fname}"}

    cfg = LiteConfig(
        output_dir=tmp_path / "out",
        formats=[ExportFormat.MD, ExportFormat.HTML],
        obsidian=True,
    )
    result = asyncio.run(
        export_parsed_article(parsed, cfg, _DummyFetcher())  # type: ignore[arg-type]
    )
    assert result.target_dir == tmp_path / "out" / "技术笔记"
    assert any(p.suffix == ".md" for p in result.files)
    assert any(p.suffix == ".html" for p in result.files)


def test_cli_help() -> None:
    runner = CliRunner()
    res = runner.invoke(app, ["--help"])
    assert res.exit_code == 0
    assert "Obsidian" in res.stdout
