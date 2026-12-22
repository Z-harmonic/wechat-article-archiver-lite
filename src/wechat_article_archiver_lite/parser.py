"""HTML parser for WeChat Official Account articles."""

from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup, Tag

from .models import ArticleMetadata, ParsedArticle
from .utils import extract_biz_mid_idx, normalize_wechat_url

_BG_URL_RE = re.compile(r"""url\(\s*['"]?(https?://[^'")\s]+)['"]?\s*\)""", re.IGNORECASE)
_CHINA_TZ = timezone(timedelta(hours=8))


class ArticleBlockedError(RuntimeError):
    """Raised when WeChat returns a verification/rate-limit or deleted article page."""


def check_blocked_or_deleted(raw_html: str) -> str | None:
    """Detect whether fetched HTML is a WeChat verification, rate-limit, or deleted page."""
    soup = BeautifulSoup(raw_html, "lxml")
    title_text = (soup.title.string or "").strip() if soup.title else ""
    body_text = soup.get_text(" ", strip=True)

    if soup.select_one("#js_content") is not None:
        return None

    checks = [
        ("wappoc_appmsgcaptcha", "触发微信环境异常验证（请稍后重试或用浏览器打开验证）"),
        ("环境异常", "触发微信环境异常验证（请稍后重试或用浏览器打开验证）"),
        ("当前环境异常", "触发微信环境异常验证（请稍后重试或用浏览器打开验证）"),
        ("操作频繁", "触发微信操作频繁限制，请稍后再试"),
        ("该内容已被发布者删除", "该文章已被发布者删除"),
        ("此内容因违规无法查看", "该文章因违规无法查看"),
        ("该公众号已被屏蔽", "该公众号已被屏蔽"),
        ("此内容发送失败无法查看", "该文章发送失败无法查看"),
        ("内容已删除", "文章内容已删除"),
    ]
    combined = f"{title_text}\n{body_text}\n{raw_html}"
    for marker, reason in checks:
        if marker in combined:
            return reason

    if "验证" in title_text and "微信" in combined:
        return "触发微信安全验证页面"
    return "未能解析到正文内容（#js_content 缺失，可能需要验证或链接已失效）"


def _extract_js_var(raw_html: str, name: str) -> str:
    patterns = [
        rf"""var\s+{re.escape(name)}\s*=\s*htmlDecode\(\s*["'](.*?)["']\s*\)""",
        rf"""var\s+{re.escape(name)}\s*=\s*["'](.*?)["']""",
        rf"""{re.escape(name)}\s*:\s*["'](.*?)["']""",
    ]
    for pattern in patterns:
        match = re.search(pattern, raw_html, re.DOTALL)
        if match:
            val = match.group(1)
            val = val.replace(r"\/", "/").replace(r"\x26amp;", "&").replace(r"\x0a", "\n")
            return html.unescape(val).strip()
    return ""


def _parse_publish_time(raw_html: str, soup: BeautifulSoup) -> str:
    ct_match = re.search(r"""var\s+ct\s*=\s*["']?(\d{9,11})["']?""", raw_html)
    if ct_match:
        ts = int(ct_match.group(1))
        return datetime.fromtimestamp(ts, tz=_CHINA_TZ).strftime("%Y-%m-%d %H:%M:%S")

    pub_el = soup.select_one("#publish_time")
    if pub_el:
        text = pub_el.get_text(strip=True)
        if text:
            return text

    create_match = re.search(r"""create_time\s*[:=]\s*["']?(\d{9,11})["']?""", raw_html)
    if create_match:
        ts = int(create_match.group(1))
        return datetime.fromtimestamp(ts, tz=_CHINA_TZ).strftime("%Y-%m-%d %H:%M:%S")

    return ""


def _text_of(soup: BeautifulSoup, selector: str) -> str:
    el = soup.select_one(selector)
    return el.get_text(" ", strip=True) if el else ""


def _clean_js_content_style(content_el: Tag) -> None:
    style = content_el.get("style")
    if isinstance(style, str) and style:
        cleaned_parts = []
        for decl in style.split(";"):
            key = decl.split(":", 1)[0].strip().lower()
            if key in {"visibility", "opacity"}:
                continue
            if decl.strip():
                cleaned_parts.append(decl.strip())
        if cleaned_parts:
            content_el["style"] = "; ".join(cleaned_parts)
        else:
            del content_el["style"]


def _normalize_image_url(raw_url: str) -> str | None:
    url = html.unescape(raw_url).strip()
    if not url or url.startswith("data:"):
        return None
    if url.startswith("//"):
        url = f"https:{url}"
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    if not url.startswith("https://"):
        return None
    return url


def parse_article_html(raw_html: str, url: str) -> ParsedArticle:
    """Parse a WeChat article HTML document into metadata, cleaned HTML, and image URLs."""
    reason = check_blocked_or_deleted(raw_html)
    if reason:
        raise ArticleBlockedError(reason)

    soup = BeautifulSoup(raw_html, "lxml")
    canonical_url = normalize_wechat_url(url)
    biz, mid, idx = extract_biz_mid_idx(canonical_url)
    if not biz:
        biz = _extract_js_var(raw_html, "__biz") or None

    title = (
        _text_of(soup, "#activity-name")
        or _extract_js_var(raw_html, "msg_title")
        or _text_of(soup, "title")
        or "未命名文章"
    )
    account_name = (
        _text_of(soup, "#js_name")
        or _extract_js_var(raw_html, "nickname")
        or "未知公众号"
    )
    author = (
        _text_of(soup, "#js_author_name")
        or _extract_js_var(raw_html, "author")
    )
    if not author:
        for span in soup.select("#meta_content .rich_media_meta_text"):
            candidate = span.get_text(" ", strip=True)
            if candidate and candidate != account_name:
                author = candidate
                break

    publish_time = _parse_publish_time(raw_html, soup)

    og_desc = soup.select_one('meta[property="og:description"]')
    digest = (
        (og_desc.get("content") or "").strip()
        if og_desc and isinstance(og_desc.get("content"), str)
        else ""
    ) or _extract_js_var(raw_html, "msg_desc")

    og_image = soup.select_one('meta[property="og:image"]')
    cover_url = (
        (og_image.get("content") or "").strip()
        if og_image and isinstance(og_image.get("content"), str)
        else ""
    ) or _extract_js_var(raw_html, "msg_cdn_url")

    content_el = soup.select_one("#js_content")
    assert content_el is not None
    _clean_js_content_style(content_el)

    for bad in content_el.select("script, style.js_darkmode__style"):
        bad.decompose()

    image_urls: list[str] = []
    seen_imgs: set[str] = set()

    def _register_img(candidate: str | None) -> str | None:
        if not candidate:
            return None
        norm = _normalize_image_url(candidate)
        if not norm:
            return None
        if norm not in seen_imgs:
            seen_imgs.add(norm)
            image_urls.append(norm)
        return norm

    for img in content_el.find_all("img"):
        raw_src = (
            img.get("data-src")
            or img.get("data-backsrc")
            or img.get("src")
        )
        norm = _register_img(raw_src if isinstance(raw_src, str) else None)
        if norm:
            img["src"] = norm
            for attr in ("data-src", "data-backsrc"):
                if attr in img.attrs:
                    del img.attrs[attr]
        elif isinstance(img.get("src"), str) and img["src"].startswith("data:"):
            img.decompose()

    for el in content_el.find_all(style=True):
        style_val = el.get("style")
        if not isinstance(style_val, str) or "url(" not in style_val:
            continue
        for match in _BG_URL_RE.finditer(style_val):
            _register_img(match.group(1))

    meta = ArticleMetadata(
        url=url,
        canonical_url=canonical_url,
        title=title,
        account_name=account_name,
        author=author,
        publish_time=publish_time,
        digest=digest,
        cover_url=cover_url,
        biz=biz,
        mid=mid,
        idx=idx,
    )

    return ParsedArticle(
        meta=meta,
        content_html=str(content_el),
        raw_html=raw_html,
        image_urls=image_urls,
    )
