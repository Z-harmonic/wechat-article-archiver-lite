"""HTTP fetcher for a single WeChat article and its image assets."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx

from .parser import ArticleBlockedError, check_blocked_or_deleted
from .utils import detect_image_extension, short_hash

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/132.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://mp.weixin.qq.com/",
}

IMAGE_HEADERS = {
    "User-Agent": DEFAULT_HEADERS["User-Agent"],
    "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
    "Referer": "https://mp.weixin.qq.com/",
}


class WeChatFetcher:
    """Async HTTP client for fetching a WeChat article and localizing images."""

    def __init__(self, timeout: float = 30.0, max_retries: int = 3) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "WeChatFetcher":
        self._client = httpx.AsyncClient(
            headers=DEFAULT_HEADERS,
            timeout=self.timeout,
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, *args: object) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError("WeChatFetcher must be used as an async context manager")
        return self._client

    async def fetch_html(self, url: str) -> str:
        """Fetch raw article HTML with retries and anti-bot checks."""
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = await self.client.get(url)
                resp.raise_for_status()
                if "wappoc_appmsgcaptcha" in str(resp.url):
                    raise ArticleBlockedError(
                        "触发微信环境异常验证（请稍后重试或用浏览器打开验证）"
                    )
                html_text = resp.text
                blocked_reason = check_blocked_or_deleted(html_text)
                if blocked_reason:
                    raise ArticleBlockedError(blocked_reason)
                return html_text
            except ArticleBlockedError:
                raise
            except (httpx.HTTPError, asyncio.TimeoutError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(1.5 * attempt)

        raise RuntimeError(f"Failed to fetch {url}: {last_exc}")

    async def download_images(
        self,
        image_urls: list[str],
        assets_dir: Path,
        *,
        concurrency: int = 6,
        filename_prefix: str = "",
    ) -> dict[str, str]:
        """Download article images into assets_dir and return {url: relative_path}."""
        if not image_urls:
            return {}

        assets_dir.mkdir(parents=True, exist_ok=True)
        sem = asyncio.Semaphore(max(1, concurrency))
        mapping: dict[str, str] = {}

        async def _download_one(index: int, img_url: str) -> None:
            digest = short_hash(img_url, 8)
            prefix = f"{filename_prefix}{index:03d}_{digest}"
            existing = list(assets_dir.glob(f"{prefix}.*"))
            if existing:
                mapping[img_url] = f"{assets_dir.name}/{existing[0].name}"
                return

            async with sem:
                for attempt in range(1, self.max_retries + 1):
                    try:
                        resp = await self.client.get(img_url, headers=IMAGE_HEADERS)
                        resp.raise_for_status()
                        data = resp.content
                        if not data:
                            return
                        ext = detect_image_extension(
                            resp.headers.get("content-type"), data, img_url
                        )
                        filename = f"{prefix}{ext}"
                        (assets_dir / filename).write_bytes(data)
                        mapping[img_url] = f"{assets_dir.name}/{filename}"
                        return
                    except (httpx.HTTPError, asyncio.TimeoutError):
                        if attempt < self.max_retries:
                            await asyncio.sleep(0.8 * attempt)

        await asyncio.gather(
            *(_download_one(idx, url) for idx, url in enumerate(image_urls, start=1))
        )
        return mapping
