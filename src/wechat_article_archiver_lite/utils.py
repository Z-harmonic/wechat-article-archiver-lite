"""Utility helpers for URL normalization, filenames, and image format detection."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from .models import ExportFormat

_TRANSIENT_QUERY_PARAMS = {
    "chksm",
    "scene",
    "subscene",
    "ascene",
    "devicetype",
    "version",
    "lang",
    "nettype",
    "exportkey",
    "pass_ticket",
    "wx_header",
    "poc_token",
    "clicktime",
    "enterid",
    "sessionid",
    "from",
    "isappinstalled",
}

_CANONICAL_QUERY_ORDER = ("__biz", "mid", "idx", "sn")


def normalize_wechat_url(url: str) -> str:
    """Normalize a WeChat MP URL into a stable canonical form."""
    raw = url.strip().replace("&amp;", "&")
    if raw.startswith("//"):
        raw = f"https:{raw}"
    parsed = urlparse(raw)
    scheme = "https" if parsed.scheme in ("http", "https", "") else parsed.scheme
    netloc = parsed.netloc.lower()
    path = parsed.path

    query = parse_qs(parsed.query, keep_blank_values=False)
    if all(k in query for k in ("__biz", "mid", "idx", "sn")):
        ordered_items = [(k, query[k][0]) for k in _CANONICAL_QUERY_ORDER]
        clean_query = urlencode(ordered_items)
    else:
        filtered = {
            k: v[0]
            for k, v in sorted(query.items())
            if k not in _TRANSIENT_QUERY_PARAMS and v
        }
        clean_query = urlencode(filtered)

    return urlunparse((scheme, netloc, path, "", clean_query, ""))


def extract_biz_mid_idx(url: str) -> tuple[str | None, str | None, str | None]:
    """Extract (__biz, mid, idx) identifiers from a WeChat URL when present."""
    query = parse_qs(urlparse(url).query)
    biz = query.get("__biz", [None])[0]
    mid = query.get("mid", [None])[0] or query.get("appmsgid", [None])[0]
    idx = query.get("idx", [None])[0] or query.get("itemidx", [None])[0]
    return biz, mid, idx


def sanitize_filename(name: str, max_len: int = 80, fallback: str = "untitled") -> str:
    """Sanitize a string into a safe, cross-platform file or directory name."""
    cleaned = re.sub(r"[\\/:*?\"<>|\r\n\t]+", "_", name).strip(" ._")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return fallback
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" ._")
    return cleaned or fallback


def short_hash(value: str, length: int = 8) -> str:
    """Return a short SHA-256 hex digest for deterministic naming."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:length]


def detect_image_extension(
    content_type: str | None, data: bytes, url: str
) -> str:
    """Infer a reliable image file extension from magic bytes, headers, or URL."""
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    head_text = data[:256].lstrip()
    if head_text.startswith((b"<svg", b"<?xml")) and b"<svg" in data[:1024]:
        return ".svg"

    if content_type:
        ct = content_type.split(";")[0].strip().lower()
        mapping = {
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/png": ".png",
            "image/gif": ".gif",
            "image/webp": ".webp",
            "image/svg+xml": ".svg",
            "image/bmp": ".bmp",
        }
        if ct in mapping:
            return mapping[ct]

    wx_fmt = parse_qs(urlparse(url).query).get("wx_fmt", [""])[0].lower()
    if wx_fmt in {"jpeg", "jpg"}:
        return ".jpg"
    if wx_fmt in {"png", "gif", "webp", "svg", "bmp"}:
        return f".{wx_fmt}"

    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"}:
        return ".jpg" if suffix == ".jpeg" else suffix
    return ".jpg"


def parse_formats(formats_value: str) -> list[ExportFormat]:
    """Parse comma-separated format string (e.g. 'md,html,pdf') into ExportFormat list."""
    items = [part.strip().lower() for part in formats_value.split(",") if part.strip()]
    if not items:
        return [ExportFormat.MD, ExportFormat.HTML, ExportFormat.PDF]
    if "all" in items:
        return [ExportFormat.MD, ExportFormat.HTML, ExportFormat.PDF]

    result: list[ExportFormat] = []
    for item in items:
        try:
            fmt = ExportFormat(item)
        except ValueError as exc:
            valid = ", ".join(f.value for f in ExportFormat)
            raise ValueError(
                f"Unsupported format '{item}'. Expected one of: {valid}, all"
            ) from exc
        if fmt not in result:
            result.append(fmt)
    return result
